import type { D1Database } from '../types/ambient.d.ts';
import { cookie, hashToken, randomToken, readCookie, reader, sessionHash } from './session.ts';

export interface GithubAuthEnv {
  DB?: D1Database;
  GITHUB_CLIENT_ID?: string;
  GITHUB_CLIENT_SECRET?: string;
  ARCHIVE_ORIGIN?: string;
}

interface OauthAttemptRow {
  state_hash: string;
  browser_hash: string;
  verifier: string;
  session_hash: string | null;
  author_id: string | null;
  return_to: string;
  expires_at: number;
}

interface GithubProfile {
  id: number;
  login: string;
  type: string;
}

const callbackPath = '/api/auth/github/callback';
const oauthCookieName = '__Host-book-github';
const now = (): number => Math.floor(Date.now() / 1000);
const headers: Record<string, string> = {
  'Cache-Control': 'no-store',
  'Referrer-Policy': 'no-referrer',
  'X-Content-Type-Options': 'nosniff',
};
const oauthCookie = (value: string = '', age: number = 0): string =>
  `${oauthCookieName}=${value}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${age}`;
const error = (message: string, status: number): Response =>
  Response.json({ error: message }, { status, headers: { ...headers, 'Set-Cookie': oauthCookie() } });

export function githubReady(env: GithubAuthEnv, request: Request): env is Required<GithubAuthEnv> {
  return !!(env.DB && env.GITHUB_CLIENT_ID && env.GITHUB_CLIENT_SECRET && new URL(request.url).protocol === 'https:' && new URL(request.url).origin === env.ARCHIVE_ORIGIN);
}

function destination(value: unknown, githubOrigin: string): string {
  if (typeof value !== 'string' || value.length > 2048 || !value.startsWith('/course/') || value.startsWith('//') || /[\r\n\\]/.test(value)) return '/course/';
  const url = new URL(value, githubOrigin);
  return url.origin === githubOrigin && url.pathname.startsWith('/course/') ? url.pathname + url.search + url.hash : '/course/';
}

function finished(githubOrigin: string, path: string, result: string, readerCookie?: string | null): Response {
  const url = new URL(path, githubOrigin);
  url.searchParams.set('github_login', result);
  const responseHeaders = new Headers({ ...headers, Location: url.href, 'Set-Cookie': oauthCookie() });
  if (readerCookie) responseHeaders.append('Set-Cookie', readerCookie);
  return new Response(null, { status: 303, headers: responseHeaders });
}

export async function cancelGithubAttempt(request: Request, db: D1Database): Promise<string> {
  const browser = readCookie(request, oauthCookieName);
  if (browser && /^[0-9a-f]{64}$/.test(browser)) {
    await db.prepare('DELETE FROM github_oauth_attempts WHERE browser_hash=?').bind(await hashToken(browser)).run();
  }
  return oauthCookie();
}

export async function startGithub(request: Request, env: GithubAuthEnv, value?: { returnTo?: unknown }): Promise<Response> {
  if (!githubReady(env, request)) return error('GitHub 로그인을 지금 사용할 수 없습니다. 이름을 설정하면 참여할 수 있습니다.', 503);
  const user = await reader(request, env.DB);
  if (user?.github) return error('다른 GitHub 계정으로 참여하려면 먼저 로그아웃해 주세요.', 409);
  const state = randomToken(), browser = randomToken(), verifier = randomToken();
  const challenge = btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))))).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '');
  const browserHash = await hashToken(browser);
  const oldBrowser = readCookie(request, oauthCookieName);
  await env.DB.batch([
    env.DB.prepare('DELETE FROM github_oauth_attempts WHERE expires_at<=? OR browser_hash=?').bind(now(), oldBrowser ? await hashToken(oldBrowser) : browserHash),
    env.DB.prepare('INSERT INTO github_oauth_attempts(state_hash,browser_hash,verifier,session_hash,author_id,return_to,expires_at) VALUES(?,?,?,?,?,?,?)').bind(await hashToken(state), browserHash, verifier, await sessionHash(request), user?.id || null, destination(value?.returnTo, env.ARCHIVE_ORIGIN), now() + 600),
  ]);
  const url = new URL('https://github.com/login/oauth/authorize');
  // An explicit empty scope avoids requesting repository, email or private profile access.
  url.search = String(new URLSearchParams({
    client_id: env.GITHUB_CLIENT_ID,
    redirect_uri: env.ARCHIVE_ORIGIN + callbackPath,
    scope: '',
    state,
    code_challenge: challenge,
    code_challenge_method: 'S256',
    prompt: 'select_account',
  }));
  return Response.json({ url: url.href }, { headers: { ...headers, 'Set-Cookie': oauthCookie(browser, 600) } });
}

async function connectIdentity(request: Request, db: D1Database, attempt: OauthAttemptRow, profile: GithubProfile): Promise<string | null> {
  const guest = attempt.author_id ? await reader(request, db) : null;
  if (attempt.author_id && (!guest || guest.github || guest.id !== attempt.author_id)) return null;
  const githubId = String(profile.id), token = randomToken(), tokenHash = await hashToken(token);
  const sourceHash = attempt.session_hash, sourceId = attempt.author_id;
  const gate = '(? IS NULL OR EXISTS (SELECT 1 FROM sessions WHERE token_hash=? AND id=? AND github_id IS NULL AND expires_at>?))';
  const proof = [sourceId, sourceHash, sourceId, now()];
  const results = await db.batch([
    db.prepare(`INSERT INTO github_accounts(github_id,author_id,name,login) SELECT ?,?,?,? WHERE ${gate} ON CONFLICT(github_id) DO UPDATE SET login=excluded.login`).bind(githubId, guest?.id || crypto.randomUUID(), guest?.name || profile.login, profile.login, ...proof),
    db.prepare(`INSERT INTO github_authors(author_id,github_id) SELECT author_id,github_id FROM github_accounts WHERE github_id=? AND ${gate} ON CONFLICT(author_id) DO NOTHING`).bind(githubId, ...proof),
    db.prepare(`INSERT INTO github_authors(author_id,github_id) SELECT ?,? WHERE ? IS NOT NULL AND ${gate} ON CONFLICT(author_id) DO NOTHING`).bind(sourceId, githubId, sourceId, ...proof),
    db.prepare(`INSERT INTO sessions(token_hash,id,name,expires_at,github_id) SELECT ?,author_id,name,?,github_id FROM github_accounts WHERE github_id=? AND ${gate} AND (? IS NULL OR EXISTS (SELECT 1 FROM github_authors WHERE author_id=? AND github_id=?))`).bind(tokenHash, now() + 2592000, githubId, ...proof, sourceId, sourceId, githubId),
    // Revoke every guest credential for the linked author, only if the new session was made.
    db.prepare('DELETE FROM sessions WHERE id=? AND token_hash<>? AND EXISTS (SELECT 1 FROM sessions WHERE token_hash=?)').bind(sourceId, tokenHash, tokenHash),
    // Linked notes keep their author IDs, colors, content and edit timestamps.
    db.prepare('UPDATE threads SET author_name=(SELECT name FROM github_accounts WHERE github_id=?) WHERE author_id=? AND EXISTS (SELECT 1 FROM sessions WHERE token_hash=?)').bind(githubId, sourceId, tokenHash),
    db.prepare('UPDATE replies SET author_name=(SELECT name FROM github_accounts WHERE github_id=?) WHERE author_id=? AND EXISTS (SELECT 1 FROM sessions WHERE token_hash=?)').bind(githubId, sourceId, tokenHash),
  ]);
  return results[3].meta.changes ? cookie(request, token) : null;
}

export async function finishGithub(
  request: Request,
  env: GithubAuthEnv,
  githubFetch: typeof fetch = fetch,
  report: (entry: Record<string, unknown>) => void = entry => console.warn(JSON.stringify(entry))
): Promise<Response> {
  if (!githubReady(env, request)) return error('GitHub 로그인을 지금 사용할 수 없습니다.', 503);
  const url = new URL(request.url), state = url.searchParams.get('state'), browser = readCookie(request, oauthCookieName);
  if (!state || !/^[0-9a-f]{64}$/.test(state) || !browser || !/^[0-9a-f]{64}$/.test(browser)) {
    return error('로그인 요청을 확인할 수 없습니다. 다시 시작해 주세요.', 400);
  }
  // DELETE RETURNING consumes the browser-bound state once, before any external request.
  const attempt = await env.DB.prepare('DELETE FROM github_oauth_attempts WHERE state_hash=? AND browser_hash=? AND expires_at>? RETURNING *').bind(await hashToken(state), await hashToken(browser), now()).first<OauthAttemptRow>();
  if (!attempt || attempt.session_hash !== await sessionHash(request)) {
    return error('로그인 요청이 만료되었거나 브라우저 세션이 바뀌었습니다. 다시 시작해 주세요.', 400);
  }
  if (url.searchParams.has('error')) return finished(env.ARCHIVE_ORIGIN, attempt.return_to, 'denied');
  const code = url.searchParams.get('code');
  if (!code || code.length > 512) return error('로그인 응답을 확인할 수 없습니다.', 400);
  const fail = (stage: string, status: number = 0): Response => {
    // Only fixed categories and HTTP status; never log codes, tokens, profiles or errors.
    report({ event: 'github_oauth_failed', stage, status });
    return finished(env.ARCHIVE_ORIGIN, attempt.return_to, 'failed');
  };
  let stage = 'exchange';
  try {
    // workerd supports manual/follow, not error. Reject non-2xx below so neither
    // the app secret nor the user's token can be forwarded by a redirect.
    const tokenResponse = await githubFetch('https://github.com/login/oauth/access_token', {
      method: 'POST',
      redirect: 'manual',
      signal: AbortSignal.timeout(10000),
      headers: { Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: env.GITHUB_CLIENT_ID,
        client_secret: env.GITHUB_CLIENT_SECRET,
        code,
        redirect_uri: env.ARCHIVE_ORIGIN + callbackPath,
        code_verifier: attempt.verifier,
      }),
    });
    if (!tokenResponse.ok) return fail('exchange_http', tokenResponse.status);
    const token = (await tokenResponse.json()) as {
      error?: string;
      access_token?: string;
      token_type?: string;
      scope?: string;
    };
    if (token.error) {
      const known = new Set(['incorrect_client_credentials', 'bad_verification_code', 'redirect_uri_mismatch']);
      return fail(known.has(token.error) ? 'exchange_' + token.error : 'exchange_error', tokenResponse.status);
    }
    // Reject inherited broad grants if this OAuth app was previously used for another purpose.
    if (typeof token.access_token !== 'string' || !token.access_token || token.token_type?.toLowerCase() !== 'bearer') {
      return fail('token_format', tokenResponse.status);
    }
    if (typeof token.scope !== 'string') return fail('token_scope_missing', tokenResponse.status);
    if (token.scope.trim()) return fail('token_scope_broad', tokenResponse.status);
    stage = 'profile';
    const profileResponse = await githubFetch('https://api.github.com/user', {
      redirect: 'manual',
      signal: AbortSignal.timeout(10000),
      headers: {
        Authorization: 'Bearer ' + token.access_token,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2026-03-10',
        'User-Agent': 'vliw-compiler-book',
      },
    });
    if (!profileResponse.ok) return fail('profile_http', profileResponse.status);
    const profile = (await profileResponse.json()) as Partial<GithubProfile>;
    if (!Number.isSafeInteger(profile.id) || (profile.id ?? 0) <= 0 || typeof profile.login !== 'string' || !/^[a-z\d](?:[a-z\d_-]{0,38})$/i.test(profile.login) || profile.type !== 'User') {
      return fail('profile_format', profileResponse.status);
    }
    stage = 'ownership';
    const readerCookie = await connectIdentity(request, env.DB, attempt, profile as GithubProfile);
    return readerCookie ? finished(env.ARCHIVE_ORIGIN, attempt.return_to, 'ok', readerCookie) : fail('ownership_rejected');
  } catch {
    return fail('exception_' + stage);
  }
}
