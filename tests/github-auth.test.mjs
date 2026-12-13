import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { makeHandler } from '../app/worker.js';
const githubOrigin = 'https://archive.example';
import { hashToken } from '../app/session.js';
import corpus from '../build/corpus.json' with { type: 'json' };

const profile = (id = 123, login = 'octocat') => ({ id, login, type: 'User', name: 'Ignored display name', email: 'ignored@example.test' });
const cookie = (response, name) => response.headers.getSetCookie().find(c => c.startsWith(name + '='))?.split(';')[0];
const readerCookie = response => cookie(response, '__Host-book-reader');
const data = { page: 'ch03-contract.html', revision: corpus.revision, anchor: { exact: 'EQ 모델', prefix: '', suffix: '', start: 1, end: 6, section: 'eq-leq' }, kind: 'proposal', body: '원래 이유', replacement: '원래 제안' };
async function fixture(run) {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const DB = await mf.getD1Database('DB');
    const journal = JSON.parse(await readFile('drizzle/meta/_journal.json', 'utf8'));
    for (const entry of journal.entries) await DB.exec((await readFile('drizzle/' + entry.tag + '.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
    const env = { DB, ARCHIVE_ORIGIN: githubOrigin, GITHUB_CLIENT_ID: 'mock-client', GITHUB_CLIENT_SECRET: 'mock-server-secret' }, calls = [], failures = [];
    let identity = profile(), tokenScope = '', external = null;
    const handler = makeHandler({ githubFetch: async (url, options) => {
      calls.push({ url, options });
      if (external) return external(url, options);
      if (url === 'https://github.com/login/oauth/access_token') return Response.json({ access_token: 'mock-only-oauth-token', scope: tokenScope, token_type: 'bearer' });
      assert.equal(url, 'https://api.github.com/user');
      assert.equal(options.headers.Authorization, 'Bearer mock-only-oauth-token');
      return Response.json(identity);
    }, githubReport: entry => failures.push(entry) });
    async function req(path, method = 'GET', value, cookies = '', origin = githubOrigin) {
      return handler(new Request(githubOrigin + path, { method, headers: { Cookie: cookies, Origin: origin, 'Content-Type': 'application/json' }, ...(value === undefined ? {} : { body: JSON.stringify(value) }) }), env);
    }
    async function guest(name = '표시 이름') {
      const response = await req('/api/session', 'POST', { name });
      return { user: await response.json(), cookie: readerCookie(response) };
    }
    async function begin(cookies = '', returnTo = '/course/ch03-contract.html#eq-leq') {
      const response = await req('/api/auth/github', 'POST', { returnTo }, cookies);
      assert.equal(response.status, 200);
      const { url } = await response.json();
      return { state: new URL(url).searchParams.get('state'), oauth: cookie(response, '__Host-book-github'), url: new URL(url), response, cookies };
    }
    async function finish(attempt, extra = '') {
      return req('/api/auth/github/callback?code=mock-code&state=' + attempt.state + extra, 'GET', undefined, [attempt.cookies, attempt.oauth].filter(Boolean).join('; '));
    }
    async function login(cookies = '', p = profile()) { identity = p; return finish(await begin(cookies)); }
    const me = async cookies => (await req('/api/me', 'GET', undefined, cookies)).json();
    const notes = async () => (await (await req('/api/threads?page=ch03-contract.html')).json()).threads;
    await run({ DB, env, calls, failures, req, guest, begin, finish, login, me, notes, setIdentity: value => { identity = value; }, setScope: value => { tokenScope = value; }, setExternal: value => { external = value; } });
  } finally { await mf.dispose(); }
}

test('optional OAuth uses fixed callback, empty scope, browser-bound state and S256; tokens stay server-side', () => fixture(async app => {
  const guest = await app.guest();
  const attempt = await app.begin(guest.cookie);
  assert.equal(attempt.url.origin, 'https://github.com');
  assert.equal(attempt.url.pathname, '/login/oauth/authorize');
  assert.equal(attempt.url.searchParams.get('redirect_uri'), githubOrigin + '/api/auth/github/callback');
  assert.equal(attempt.url.searchParams.get('scope'), '');
  assert.equal(attempt.url.searchParams.get('code_challenge_method'), 'S256');
  assert.match(attempt.url.searchParams.get('code_challenge'), /^[\w-]{43}$/);
  assert.match(attempt.response.headers.get('Set-Cookie'), /HttpOnly; Secure; SameSite=Lax; Max-Age=600/);
  assert.equal(attempt.response.headers.get('Cache-Control'), 'no-store');
  const response = await app.finish(attempt);
  assert.equal(response.status, 303);
  assert.equal(new URL(response.headers.get('Location')).hash, '#eq-leq');
  assert.match(response.headers.get('Location'), /github_login=ok/);
  assert.match(response.headers.get('Set-Cookie'), /Max-Age=0/);
  const accountCookie = readerCookie(response), user = await app.me(accountCookie);
  assert.equal(user.id, guest.user.id);
  assert.equal(user.name, guest.user.name);
  assert.deepEqual(user.github, { id: '123', login: 'octocat' });
  assert.deepEqual(user.authorIds, [guest.user.id]);
  assert.notEqual(accountCookie, guest.cookie);
  assert.equal(await app.me(guest.cookie), null);
  assert.equal(app.calls.length, 2);
  const exchange = app.calls[0].options.body;
  assert.equal(exchange.get('client_secret'), app.env.GITHUB_CLIENT_SECRET);
  const expected = Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(exchange.get('code_verifier')))).toString('base64url');
  assert.equal(attempt.url.searchParams.get('code_challenge'), expected);
  assert.equal(exchange.get('redirect_uri'), githubOrigin + '/api/auth/github/callback');
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_oauth_attempts').first()).n, 0);
  const stored = JSON.stringify((await app.DB.prepare('SELECT * FROM sessions').all()).results) + JSON.stringify((await app.DB.prepare('SELECT * FROM github_accounts').all()).results);
  for (const secret of ['mock-only-oauth-token', 'mock-server-secret', 'ignored@example.test', accountCookie.split('=')[1]]) assert.ok(!stored.includes(secret));
  assert.equal(await response.text(), '');
}));

test('numeric identity restores ownership across devices and links only the current guest without changing author IDs', () => fixture(async app => {
  const first = await app.guest('첫 이름');
  const firstId = (await (await app.req('/api/threads', 'POST', data, first.cookie)).json()).id;
  const firstLogin = await app.login(first.cookie), accountCookie = readerCookie(firstLogin);
  const second = await app.guest('두 번째 이름');
  const secondId = (await (await app.req('/api/threads', 'POST', data, second.cookie)).json()).id;
  await app.req(`/api/threads/${secondId}/replies`, 'POST', { body: '옛 브라우저 답글' }, second.cookie);
  const outsider = await app.guest('첫 이름');
  await app.req(`/api/threads/${secondId}/replies`, 'POST', { body: '다른 독자 답글' }, outsider.cookie);
  const before = await app.notes();
  const returning = await app.login(second.cookie, profile(123, 'renamed-login')), returningCookie = readerCookie(returning);
  const restored = await app.me(returningCookie);
  assert.equal(restored.id, first.user.id);
  assert.equal(restored.name, '첫 이름');
  assert.equal(restored.github.login, 'renamed-login');
  assert.deepEqual(new Set(restored.authorIds), new Set([first.user.id, second.user.id]));
  assert.equal(await app.me(second.cookie), null);
  assert.equal((await app.me(accountCookie)).github.login, 'renamed-login');
  const after = await app.notes();
  for (const note of after) {
    const old = before.find(t => t.id === note.id);
    assert.equal(note.author_id, old.author_id);
    assert.equal(note.updated_at, old.updated_at);
    assert.equal(note.body, old.body);
    assert.equal(note.author_github_login, 'renamed-login');
  }
  for (const id of [firstId, secondId]) {
    const row = after.find(t => t.id === id);
    assert.equal((await app.req('/api/threads/' + id, 'PATCH', { ...data, body: '계정에서 수정', expected_updated_at: row.updated_at }, returningCookie)).status, 200);
    assert.equal((await app.req('/api/threads/' + id, 'DELETE', undefined, outsider.cookie)).status, 403);
  }
  const renamed = await app.req('/api/session', 'POST', { name: '새 자유 이름' }, returningCookie);
  assert.equal((await renamed.json()).name, '새 자유 이름');
  assert.equal((await app.me(accountCookie)).name, '새 자유 이름');
  assert.ok((await app.notes()).every(t => t.author_name === '새 자유 이름'));
  const secondThread = (await app.notes()).find(t => t.id === secondId);
  assert.equal(secondThread.replies.find(r => r.author_id === second.user.id).author_name, '새 자유 이름');
  assert.equal((await app.req('/api/threads/' + secondId, 'DELETE', undefined, accountCookie)).status, 200);
  const retained = (await app.notes()).find(t => t.id === secondId);
  assert.ok(retained.deleted_at);
  assert.deepEqual(retained.replies.map(r => r.body), ['다른 독자 답글']);
  // The same display name and profile fields never select an existing account.
  const otherLogin = await app.login(outsider.cookie, profile(456, 'other-login'));
  assert.equal((await app.me(readerCookie(otherLogin))).id, outsider.user.id);
  assert.equal((await app.req('/api/threads/' + firstId, 'DELETE', undefined, readerCookie(otherLogin))).status, 403);
  assert.equal((await app.req('/api/auth/github', 'POST', {}, accountCookie)).status, 409);
}));

test('managed GitHub.com usernames with enterprise underscore suffix are accepted', () => fixture(async app => {
  const response = await app.login('', profile(987, 'mona-cat_octo'));
  assert.equal(new URL(response.headers.get('Location')).searchParams.get('github_login'), 'ok');
  assert.equal((await app.me(readerCookie(response))).github.login, 'mona-cat_octo');
}));

test('state requires the original browser and session, expires and cannot be replayed', () => fixture(async app => {
  const guest = await app.guest();
  const attempt = await app.begin(guest.cookie);
  assert.equal((await app.req('/api/auth/github', 'POST', {}, '', 'https://attacker.test')).status, 403);
  const noBrowser = await app.req('/api/auth/github/callback?code=mock-code&state=' + attempt.state, 'GET', undefined, guest.cookie);
  assert.equal(noBrowser.status, 400);
  const wrongBrowser = await app.req('/api/auth/github/callback?code=mock-code&state=' + attempt.state, 'GET', undefined, guest.cookie + '; __Host-book-github=' + 'b'.repeat(64));
  assert.equal(wrongBrowser.status, 400);
  assert.equal(app.calls.length, 0);
  assert.equal((await app.finish(attempt)).status, 303);
  assert.equal((await app.finish(attempt)).status, 400);
  assert.equal(app.calls.length, 2);
  const expired = await app.begin();
  await app.DB.prepare('UPDATE github_oauth_attempts SET expires_at=0').run();
  assert.equal((await app.finish(expired)).status, 400);
  const changed = await app.begin();
  const differentGuest = await app.guest();
  changed.cookies = differentGuest.cookie;
  assert.equal((await app.finish(changed)).status, 400);
  assert.equal(app.calls.length, 2);
}));

test('logout revokes server credentials and pending login; all-device logout preserves notes and account recovery', () => fixture(async app => {
  const guest = await app.guest();
  const id = (await (await app.req('/api/threads', 'POST', data, guest.cookie)).json()).id;
  const first = readerCookie(await app.login(guest.cookie));
  const second = readerCookie(await app.login());
  assert.equal((await app.me(second)).id, guest.user.id);
  assert.equal((await app.req('/api/session', 'DELETE', undefined, first, 'https://attacker.test')).status, 403);
  assert.ok(await app.me(first));
  await app.req('/api/session', 'DELETE', undefined, first);
  assert.equal(await app.me(first), null);
  assert.ok(await app.me(second));
  await app.req('/api/session?all=1', 'DELETE', undefined, second);
  assert.equal(await app.me(second), null);
  const recovered = readerCookie(await app.login());
  assert.equal((await app.req('/api/threads/' + id, 'DELETE', undefined, recovered)).status, 200);
  const pending = await app.begin();
  await app.req('/api/session', 'DELETE', undefined, pending.oauth);
  assert.equal((await app.finish(pending)).status, 400);
}));

test('cancellation, upstream errors, broad grants and invalid profiles never claim guest notes', () => fixture(async app => {
  const guest = await app.guest();
  const denied = await app.finish(await app.begin(guest.cookie), '&error=access_denied');
  assert.match(denied.headers.get('Location'), /github_login=denied/);
  assert.equal(app.calls.length, 0);
  app.setScope('repo,user:email');
  assert.match((await app.login(guest.cookie)).headers.get('Location'), /github_login=failed/);
  assert.equal(app.calls.length, 1);
  app.setScope('');
  for (const invalid of [{ ...profile(), id: 0 }, { ...profile(), id: Number.MAX_SAFE_INTEGER + 1 }, { ...profile(), login: '<script>' }, { ...profile(), type: 'Organization' }]) {
    assert.match((await app.login(guest.cookie, invalid)).headers.get('Location'), /github_login=failed/);
  }
  app.setExternal(async () => { throw new TypeError('network unavailable'); });
  assert.match((await app.login(guest.cookie)).headers.get('Location'), /github_login=failed/);
  assert.deepEqual(await app.me(guest.cookie), guest.user);
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_accounts').first()).n, 0);
}));

test('OAuth failure diagnostics identify the stage without credentials or profile data', () => fixture(async app => {
  const guest = await app.guest();
  const secret = 'private-token-or-code-not-for-logs';
  const cases = [
    { token: { error: 'incorrect_client_credentials', error_description: secret }, stage: 'exchange_incorrect_client_credentials', status: 200 },
    { token: { error: secret, error_description: secret }, stage: 'exchange_error', status: 200 },
    { token: { access_token: secret, token_type: 'bearer' }, stage: 'token_scope_missing', status: 200 },
    { token: { access_token: secret, token_type: 'bearer', scope: 'repo' }, stage: 'token_scope_broad', status: 200 },
    { profileStatus: 401, stage: 'profile_http', status: 401 },
    { throws: true, stage: 'exception_profile', status: 0 },
  ];
  for (const c of cases) {
    app.setExternal(async url => {
      if (url.endsWith('/access_token')) return Response.json(c.token || { access_token: secret, token_type: 'bearer', scope: '' });
      if (c.throws) throw new Error(secret);
      return Response.json({ message: secret }, { status: c.profileStatus || 200 });
    });
    assert.match((await app.login(guest.cookie)).headers.get('Location'), /github_login=failed/);
    assert.deepEqual(app.failures.at(-1), { event: 'github_oauth_failed', stage: c.stage, status: c.status });
  }
  assert.ok(!JSON.stringify(app.failures).includes(secret));
  assert.deepEqual(await app.me(guest.cookie), guest.user);
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_accounts').first()).n, 0);
}));

test('revoking or expiring the guest during OAuth cannot link its ownership', () => fixture(async app => {
  const guest = await app.guest();
  const attempt = await app.begin(guest.cookie);
  app.setExternal(async url => {
    if (url.endsWith('/access_token')) return Response.json({ access_token: 'mock-token', scope: '', token_type: 'bearer' });
    await app.req('/api/session', 'DELETE', undefined, guest.cookie);
    return Response.json(profile());
  });
  assert.match((await app.finish(attempt)).headers.get('Location'), /github_login=failed/);
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_authors').first()).n, 0);
  const expiredGuest = await app.guest();
  const expired = await app.begin(expiredGuest.cookie);
  await app.DB.prepare('UPDATE sessions SET expires_at=0').run();
  app.setExternal(null);
  assert.match((await app.finish(expired)).headers.get('Location'), /github_login=failed/);
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_authors').first()).n, 0);
}));

test('conflicting author links cannot transfer an account or invalidate another account session', () => fixture(async app => {
  const owner = await app.guest();
  const signedIn = readerCookie(await app.login(owner.cookie, profile(123, 'owner')));
  // Simulate a stale guest credential left by legacy/manual data; do not trust its author ID alone.
  const stale = 'a'.repeat(64);
  await app.DB.prepare('INSERT INTO sessions(token_hash,id,name,expires_at) VALUES(?,?,?,?)').bind(await hashToken(stale), owner.user.id, 'same name', Math.floor(Date.now() / 1000) + 600).run();
  assert.equal(await app.me('__Host-book-reader=' + stale), null);
  const response = await app.login('__Host-book-reader=' + stale, profile(456, 'attacker'));
  assert.match(response.headers.get('Location'), /github_login=ok/);
  const separate = await app.me(readerCookie(response));
  assert.equal(separate.github.id, '456');
  assert.notEqual(separate.id, owner.user.id);
  assert.ok(!separate.authorIds.includes(owner.user.id));
  assert.equal((await app.me(signedIn)).github.id, '123');
  assert.equal((await app.DB.prepare('SELECT github_id FROM github_authors WHERE author_id=?').bind(owner.user.id).first()).github_id, '123');
}));

test('unconfigured or noncanonical hosts keep public reading and anonymous participation; return URL is local', () => fixture(async app => {
  delete app.env.GITHUB_CLIENT_SECRET;
  const config = await (await app.req('/api/config')).json();
  assert.equal(config.githubReady, false);
  assert.equal(config.commentsReady, true);
  assert.equal((await app.req('/api/auth/github', 'POST', {})).status, 503);
  assert.equal((await app.req('/course/ch03-contract.html')).status, 200);
  assert.ok((await app.guest()).user.id);
  app.env.GITHUB_CLIENT_SECRET = 'mock-server-secret';
  for (const value of ['https://attacker.test/', '//attacker.test/', '/course/../../api/me', '/course/\\attacker.test', '/api/me']) {
    const response = await app.finish(await app.begin('', value));
    const destination = new URL(response.headers.get('Location'));
    assert.equal(destination.origin, githubOrigin);
    assert.equal(destination.pathname, '/course/');
  }
  const preview = await makeHandler()(new Request('https://preview.test/api/config'), app.env);
  assert.equal((await preview.json()).githubReady, false);
}));

test('concurrent links from one guest credential can bind ownership to only one GitHub account', () => fixture(async app => {
  const guest = await app.guest();
  const noteId = (await (await app.req('/api/threads', 'POST', data, guest.cookie)).json()).id;
  const attempts = await Promise.all([app.begin(guest.cookie), app.begin(guest.cookie)]);
  let arrived = 0, release;
  const bothProfiles = new Promise(resolve => { release = resolve; });
  app.setExternal(async (url, options) => {
    if (url.endsWith('/access_token')) return Response.json({ access_token: options.body.get('code'), scope: '', token_type: 'bearer' });
    if (++arrived === 2) release();
    await bothProfiles;
    return Response.json(options.headers.Authorization.endsWith('code-a') ? profile(123, 'account-a') : profile(456, 'account-b'));
  });
  const responses = await Promise.all(attempts.map((attempt, i) => app.req('/api/auth/github/callback?state=' + attempt.state + '&code=' + (i ? 'code-b' : 'code-a'), 'GET', undefined, guest.cookie + '; ' + attempt.oauth)));
  const winners = responses.filter(response => readerCookie(response));
  assert.equal(winners.length, 1);
  assert.equal(responses.filter(response => response.headers.get('Location').includes('github_login=failed')).length, 1);
  const winnerCookie = readerCookie(winners[0]), winner = await app.me(winnerCookie);
  assert.equal(winner.id, guest.user.id);
  assert.equal(await app.me(guest.cookie), null);
  assert.equal((await app.DB.prepare('SELECT github_id FROM github_authors WHERE author_id=?').bind(guest.user.id).first()).github_id, winner.github.id);
  assert.equal((await app.DB.prepare('SELECT count(*) AS n FROM github_accounts').first()).n, 1);
  assert.equal((await app.req('/api/threads/' + noteId, 'DELETE', undefined, winnerCookie)).status, 200);
}));
