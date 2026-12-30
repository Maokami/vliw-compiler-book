import type { DurableObjectNamespace, DurableObjectState, RateLimiter } from '../types/ambient.d.ts';

export interface IntakeWorkerEnv {
  INTAKE_RATE: RateLimiter;
  INTAKE: DurableObjectNamespace;
  TURNSTILE_SECRET?: string;
  GITHUB_APP_CLIENT_ID?: string;
  GITHUB_INSTALLATION_ID?: string;
  GITHUB_APP_PRIVATE_KEY: string;
  GITHUB_APP_SLUG?: string;
}

interface RawSubmissionInput {
  consent?: unknown;
  id?: unknown;
  mode?: unknown;
  language?: unknown;
  chapter?: unknown;
  anchor?: unknown;
  revision?: unknown;
  title?: unknown;
  text?: unknown;
  quote?: unknown;
  token?: unknown;
  retry?: unknown;
}

interface NormalizedSubmission {
  id: string;
  mode: 'question' | 'correction';
  language: 'en' | 'ko';
  chapter: string;
  anchor: string;
  revision: string;
  title: string;
  text: string;
  quote: string;
}

interface SubmissionRow {
  id: string;
  fingerprint: string;
  started: number;
  number: number | null;
}

interface GitHubIssue {
  number?: number;
  html_url?: string;
  pull_request?: unknown;
  user?: { login?: string; type?: string };
  labels?: Array<{ name?: string }>;
  body?: string;
}

type Fetcher = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

const SITE_ORIGIN = 'https://maokami.github.io';
const SITE = SITE_ORIGIN + '/vliw-compiler-book';
const REPOSITORY = 'Maokami/vliw-compiler-book';
const API = 'https://api.github.com';
const ISSUES = API + '/repos/' + REPOSITORY + '/issues';
const ISSUE_URL = 'https://github.com/' + REPOSITORY + '/issues/';
const LABEL = 'textbook feedback';
const MAX_BYTES = 32 * 1024;
const MINUTE = 60_000;
const DAY = 24 * 60 * MINUTE;

function result(status: string, code: number, detail: Record<string, unknown> = {}): Response {
  return Response.json({status, ...detail}, {status: code});
}
const blocked = (code: number): Response => result('blocked', code);
const unsent = (code: number, reason: string): Response => result('not_sent', code, {reason});
const unknown = (): Response => result('unknown', 503);
const received = (number: number): Response => result('received', 200, {number, url: ISSUE_URL + number});

async function readSubmission(request: Request): Promise<RawSubmissionInput | null> {
  if (request.headers.get('Content-Type') !== 'application/json' || !request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  let bytes = 0;
  let json = '';
  try {
    for (;;) {
      const {value, done} = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > MAX_BYTES) {
        void reader.cancel().catch(() => {});
        return null;
      }
      json += decoder.decode(value, {stream: true});
    }
    return JSON.parse(json + decoder.decode()) as RawSubmissionInput;
  } catch {
    return null;
  }
}

function normalize(input: RawSubmissionInput | null): NormalizedSubmission | null {
  if (!input || input.consent !== true) return null;
  const {id, mode, language, chapter, anchor, revision, title, text, quote, token} = input;
  if (typeof id !== 'string' || !/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(id)
      || (mode !== 'question' && mode !== 'correction') || (language !== 'en' && language !== 'ko')
      || typeof chapter !== 'string' || !/^(?:ch\d{2}-[a-z0-9-]{1,80}|ap[A-Z]-[a-z0-9-]{1,80})$/.test(chapter)
      || typeof anchor !== 'string' || !/^[a-zA-Z0-9_-]{1,240}$/.test(anchor)
      || typeof revision !== 'string' || !/^[a-f0-9]{40}$/.test(revision)
      || typeof title !== 'string' || !title.trim() || /[\r\n]/.test(title) || [...title.trim()].length > 120
      || typeof text !== 'string' || !text.trim() || text.length > 4000
      || typeof quote !== 'string' || quote.length > 1200
      || typeof token !== 'string' || !token || token.length > 2048) return null;
  return {id, mode, language, chapter, anchor, revision, title: title.trim(), text: text.trim(), quote};
}

async function verifyChallenge(fetcher: Fetcher, secret: string, token: string, ip: string): Promise<boolean> {
  const response = await fetcher('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
    method: 'POST', redirect: 'manual', signal: AbortSignal.timeout(6000),
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({secret, response: token, remoteip: ip}),
  });
  if (!response.ok) return false;
  const answer = (await response.json()) as {success?: boolean; hostname?: string; action?: string};
  return answer.success === true && answer.hostname === 'maokami.github.io' && answer.action === 'vliw-feedback';
}

export default {
  async fetch(request: Request, env: IntakeWorkerEnv, _context?: unknown, fetcher: Fetcher = fetch): Promise<Response> {
    const url = new URL(request.url);
    if (url.pathname !== '/submit') return blocked(404);
    if (request.headers.get('Origin') !== SITE_ORIGIN) return blocked(403);
    const headers: Record<string, string> = {'Access-Control-Allow-Origin': SITE_ORIGIN, 'Cache-Control': 'no-store'};
    if (request.method === 'OPTIONS') {
      return new Response(null, {status: 204, headers: {...headers,
        'Access-Control-Allow-Methods': 'POST', 'Access-Control-Allow-Headers': 'Content-Type',
        'Access-Control-Max-Age': '600'}});
    }
    async function submit(): Promise<Response> {
      if (request.method !== 'POST') return blocked(405);
      const ip = request.headers.get('CF-Connecting-IP');
      if (!ip) return blocked(403);
      if (!(await env.INTAKE_RATE.limit({key: ip})).success) return blocked(429);
      const input = await readSubmission(request);
      const submission = normalize(input);
      if (!submission || !input) return blocked(400);
      if (!env.TURNSTILE_SECRET) return blocked(503);
      try {
        if (!(await verifyChallenge(fetcher, env.TURNSTILE_SECRET, String(input.token), ip))) return blocked(403);
      } catch {
        return blocked(503);
      }
      return env.INTAKE.getByName('vliw-compiler-book').fetch(new Request('https://intake.internal/', {
        method: 'POST', body: JSON.stringify({...submission, retry: input.retry === true}),
      }));
    }
    // A response lost between the object and the Worker may follow an Issue write.
    let response: Response;
    try { response = await submit(); } catch { response = unknown(); }
    return new Response(response.body, {status: response.status, headers: {...Object.fromEntries(response.headers), ...headers}});
  },
};

function base64url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
}
const encoder = new TextEncoder();
async function digest(value: string): Promise<string> {
  return base64url(new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(value))));
}

function github(token: string, options?: RequestInit): RequestInit {
  return {
    redirect: 'manual', signal: AbortSignal.timeout(8000), ...options,
    headers: {
      Authorization: 'Bearer ' + token, Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'vliw-reader-intake',
      'Content-Type': 'application/json',
    },
  };
}

async function installationToken(env: IntakeWorkerEnv, fetcher: Fetcher): Promise<string> {
  if (!env.GITHUB_APP_CLIENT_ID || !/^[0-9]+$/.test(env.GITHUB_INSTALLATION_ID ?? '')) throw new Error();
  const pem = env.GITHUB_APP_PRIVATE_KEY.match(/^\s*-----BEGIN PRIVATE KEY-----([\s\S]+)-----END PRIVATE KEY-----\s*$/);
  if (!pem) throw new Error();
  const key = await crypto.subtle.importKey('pkcs8', Uint8Array.from(atob(pem[1]), c => c.charCodeAt(0)),
    {name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256'}, false, ['sign']);
  const now = Math.floor(Date.now() / 1000);
  const claims = {iat: now - 60, exp: now + 540, iss: env.GITHUB_APP_CLIENT_ID};
  const unsigned = [JSON.stringify({alg: 'RS256', typ: 'JWT'}), JSON.stringify(claims)]
    .map(value => base64url(encoder.encode(value))).join('.');
  const signature = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', key, encoder.encode(unsigned));
  const response = await fetcher(API + '/app/installations/' + env.GITHUB_INSTALLATION_ID + '/access_tokens',
    github(unsigned + '.' + base64url(new Uint8Array(signature)), {
      method: 'POST', body: JSON.stringify({repositories: ['vliw-compiler-book'], permissions: {issues: 'write'}}),
    }));
  if (response.status !== 201) throw new Error();
  const credentials = (await response.json()) as {token?: string};
  if (!credentials.token) throw new Error();
  return credentials.token;
}

function issuePayload(submission: Omit<NormalizedSubmission, 'id'>, marker: string) {
  const {chapter, text, quote, language, revision, mode, title} = submission;
  const location = new URL(SITE + '/course/' + chapter + '.html');
  location.hash = submission.anchor;
  return {
    title: '[' + chapter + '] ' + title,
    // The existing mirror reads the first public course URL in the body.
    body: [location.href, 'Revision: ' + revision, 'Kind: ' + mode, 'Language: ' + language,
      text, quote && '> ' + quote.replaceAll('\n', '\n> '), marker]
      .filter(Boolean).join('\n\n'),
    labels: mode === 'question' ? [LABEL, 'question'] : [LABEL],
  };
}

const declined = new Set([400, 401, 403, 404, 410, 422, 429]);
// Positive numbers are GitHub receipts. Null reserves a write that may have happened.
const LOCATION_REJECTED = 0;

export class ReaderIntake {
  storage: DurableObjectState['storage'];
  sql: DurableObjectState['storage']['sql'];
  env: IntakeWorkerEnv;
  fetcher: Fetcher;
  authorize: typeof installationToken;

  constructor(
    state: DurableObjectState,
    env: IntakeWorkerEnv,
    fetcher: Fetcher = fetch.bind(globalThis),
    authorize: typeof installationToken = installationToken
  ) {
    this.storage = state.storage;
    this.sql = state.storage.sql;
    this.env = env;
    this.fetcher = fetcher;
    this.authorize = authorize;
    this.sql.exec(`CREATE TABLE IF NOT EXISTS submissions
      (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, started INTEGER NOT NULL, number INTEGER)`);
    this.sql.exec(`CREATE TABLE IF NOT EXISTS quota
      (kind TEXT PRIMARY KEY, bucket INTEGER NOT NULL, count INTEGER NOT NULL)`);
  }

  takeQuota(kind: string, duration: number, limit: number): boolean {
    const bucket = Math.floor(Date.now() / duration);
    return this.sql.exec(`
      INSERT INTO quota VALUES (?, ?, 1)
      ON CONFLICT(kind) DO UPDATE SET bucket = excluded.bucket,
      count = CASE WHEN quota.bucket = excluded.bucket THEN quota.count + 1 ELSE 1 END
      WHERE quota.bucket != excluded.bucket OR quota.count < ?
      RETURNING count`, kind, bucket, limit).toArray().length > 0;
  }

  takeSubmissionQuota(now: number): boolean {
    return this.sql.exec(`
      WITH limits(kind, bucket, maximum) AS (VALUES ('minute', ?, 5), ('daily', ?, 40))
      INSERT INTO quota
      SELECT kind, bucket, 1 FROM limits
      WHERE NOT EXISTS (
        SELECT 1 FROM quota JOIN limits USING (kind, bucket) WHERE count >= maximum
      )
      ON CONFLICT(kind) DO UPDATE SET bucket = excluded.bucket,
      count = CASE WHEN quota.bucket = excluded.bucket THEN quota.count + 1 ELSE 1 END
      RETURNING kind`, Math.floor(now / MINUTE), Math.floor(now / DAY)).toArray().length > 0;
  }

  confirmed(issue: GitHubIssue | null | undefined, marker: string): issue is GitHubIssue & { number: number } {
    return Boolean(issue && Number.isSafeInteger(issue.number) && (issue.number ?? 0) > 0
      && issue.html_url === ISSUE_URL + issue.number && !issue.pull_request
      && issue.user?.login === this.env.GITHUB_APP_SLUG + '[bot]' && issue.user?.type === 'Bot'
      && issue.labels?.some(label => label.name === LABEL)
      && issue.body?.endsWith('\n\n' + marker));
  }

  async recover(row: SubmissionRow, id: string, marker: string): Promise<Response> {
    if (!this.takeQuota('lookup', DAY, 120)) return unknown();
    const token = await this.authorize(this.env, this.fetcher);
    const since = new Date(row.started - MINUTE).toISOString();
    const url = ISSUES + '?state=all&sort=created&direction=desc&per_page=100&since=' + encodeURIComponent(since);
    const response = await this.fetcher(url, github(token));
    if (!response.ok) return unknown();
    const issues = (await response.json()) as GitHubIssue[];
    const issue = issues.find(item => this.confirmed(item, marker));
    // Absence (including out-of-page results) never authorizes another create.
    if (!issue || !this.confirmed(issue, marker)) return unknown();
    this.sql.exec('UPDATE submissions SET number = ? WHERE id = ?', issue.number, id);
    return received(issue.number);
  }

  rejectLocation(id: string): Response {
    // Keep the rejection so a late copy of this request cannot create an Issue.
    this.sql.exec('UPDATE submissions SET number = ? WHERE id = ?', LOCATION_REJECTED, id);
    return unsent(422, 'location');
  }

  async fetch(request: Request): Promise<Response> {
    const payload = (await request.json()) as NormalizedSubmission & { retry?: boolean };
    const {id, retry, ...submission} = payload;
    const fingerprint = await digest(JSON.stringify(submission));
    const marker = '<!-- reader-intake: ' + await digest(id + ':' + fingerprint) + ' -->';
    try {
      const [row] = this.sql.exec<SubmissionRow>('SELECT * FROM submissions WHERE id = ?', id).toArray();
      if (row) {
        if (row.fingerprint !== fingerprint) return result('conflict', 409);
        if (row.number === LOCATION_REJECTED) return unsent(422, 'location');
        return row.number ? received(row.number) : await this.recover(row, id, marker);
      }
      // An earlier request can still be waiting at Siteverify when a recheck arrives.
      const declinedAttempt = (code: number, reason: string): Response => retry ? unknown() : unsent(code, reason);
      const started = Date.now();
      // Keep the lookup, quota check and reservation synchronous in the same object.
      if (!this.takeSubmissionQuota(started)) return declinedAttempt(429, 'limit');
      this.sql.exec('INSERT INTO submissions (id, fingerprint, started) VALUES (?, ?, ?)', id, fingerprint, started);
      const reject = (code: number, reason: string): Response => {
        this.sql.exec('DELETE FROM submissions WHERE id = ?', id);
        return declinedAttempt(code, reason);
      };
      let token: string;
      try {
        const location = await this.fetcher(SITE + '/course/locations/' + submission.chapter + '.json', {
          cache: 'no-store', redirect: 'manual', signal: AbortSignal.timeout(6000),
        });
        if (location.status === 404) return this.rejectLocation(id);
        if (!location.ok) return reject(503, 'location-unavailable');
        const {revision, anchors} = (await location.json()) as {revision?: unknown; anchors?: unknown};
        if (!Array.isArray(anchors) || typeof revision !== 'string') return reject(503, 'location-unavailable');
        if (revision !== submission.revision || !anchors.includes(submission.anchor)) return this.rejectLocation(id);
        if (!this.env.GITHUB_APP_SLUG) return reject(503, 'github');
        token = await this.authorize(this.env, this.fetcher);
      } catch {
        return reject(503, 'service');
      }
      // The reservation must be durable before GitHub can create an Issue.
      await this.storage.sync();
      const response = await this.fetcher(ISSUES, github(token, {
        method: 'POST', body: JSON.stringify(issuePayload(submission, marker)),
      }));
      if (declined.has(response.status)) {
        const limit = response.status === 429 || (response.status === 403
          && (response.headers.get('Retry-After') || response.headers.get('X-RateLimit-Remaining') === '0'));
        return reject(limit ? 429 : 503, limit ? 'limit' : 'github');
      }
      if (response.status !== 201) return unknown();
      const issue = (await response.json()) as GitHubIssue;
      if (!this.confirmed(issue, marker)) return unknown();
      this.sql.exec('UPDATE submissions SET number = ? WHERE id = ?', issue.number, id);
      return received(issue.number);
    } catch {
      return unknown();
    }
  }
}
