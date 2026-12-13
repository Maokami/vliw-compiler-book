import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { Miniflare } from 'miniflare';
const githubOrigin = 'https://archive.example';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';

// Keep global fetch inside workerd: replacing it in Node hid unsupported
// RequestInit options even though the provider responses looked correct.
const bundle = await build({
  stdin: {
    contents: `import { makeHandler } from './app/worker.js';
      const failures = [];
      const handler = makeHandler({ githubReport: value => failures.push(value) });
      export default { fetch(request, env) {
        if (new URL(request.url).pathname === '/__test_failures') return Response.json(failures);
        return handler(request, env);
      } };`,
    resolveDir: process.cwd(),
  },
  bundle: true, write: false, format: 'esm', platform: 'browser', target: 'es2022',
});

async function runtime(provider, run) {
  const calls = [];
  const mf = new Miniflare({
    modules: true, script: bundle.outputFiles[0].text,
    // Replace only the transport. workerd still builds and dispatches the
    // actual fetch requests and applies its own redirect behavior.
    outboundService: request => { calls.push(request.url); return provider(request); },
    d1Databases: ['DB'],
    bindings: { ARCHIVE_ORIGIN: githubOrigin, GITHUB_CLIENT_ID: 'runtime-test-client', GITHUB_CLIENT_SECRET: 'runtime-test-secret' },
  });
  try {
    await applyLocalMigrations(await mf.getD1Database('DB'));
    const req = (path, options = {}) => mf.dispatchFetch(githubOrigin + path, options);
    const start = await req('/api/auth/github', {
      method: 'POST', headers: { Origin: githubOrigin, 'Content-Type': 'application/json' }, body: '{}',
    });
    assert.equal(start.status, 200);
    const { url } = await start.json();
    const cookie = start.headers.getSetCookie().find(value => value.startsWith('__Host-book-github=')).split(';')[0];
    const finish = () => req('/api/auth/github/callback?code=runtime-test-code&state=' + new URL(url).searchParams.get('state'), {
      headers: { Cookie: cookie }, redirect: 'manual',
    });
    await run({ calls, finish, req });
  } finally {
    await mf.dispose();
  }
}

test('workerd runs the actual OAuth handler through token exchange and profile fetch', () => runtime(request => {
  if (request.url === 'https://github.com/login/oauth/access_token') {
    assert.equal(request.method, 'POST');
    return Response.json({ access_token: 'runtime-only-token', token_type: 'bearer', scope: '' });
  }
  assert.equal(request.url, 'https://api.github.com/user');
  assert.equal(request.headers.get('Authorization'), 'Bearer runtime-only-token');
  return Response.json({ id: 123, login: 'runtime-reader', type: 'User' });
}, async ({ calls, finish, req }) => {
  const response = await finish();
  assert.equal(response.status, 303);
  assert.equal(new URL(response.headers.get('Location')).searchParams.get('github_login'), 'ok');
  const cookie = response.headers.getSetCookie().find(value => value.startsWith('__Host-book-reader=')).split(';')[0];
  const me = await (await req('/api/me', { headers: { Cookie: cookie } })).json();
  assert.deepEqual(me.github, { id: '123', login: 'runtime-reader' });
  assert.deepEqual(await (await req('/__test_failures')).json(), []);
  assert.equal(calls.length, 2);
}));

test('workerd rejects provider redirects without forwarding credentials to another origin', () => runtime(request => {
  if (request.url === 'https://github.com/login/oauth/access_token') return new Response(null, { status: 302, headers: { Location: 'https://unexpected.invalid/collect' } });
  return Response.json({});
}, async ({ calls, finish, req }) => {
  const response = await finish();
  assert.equal(new URL(response.headers.get('Location')).searchParams.get('github_login'), 'failed');
  assert.deepEqual(await (await req('/__test_failures')).json(), [{ event: 'github_oauth_failed', stage: 'exchange_http', status: 302 }]);
  assert.deepEqual(calls, ['https://github.com/login/oauth/access_token']);
}));

test('workerd rejects profile redirects without forwarding the access token', () => runtime(request => {
  if (request.url === 'https://github.com/login/oauth/access_token') return Response.json({ access_token: 'runtime-only-token', token_type: 'bearer', scope: '' });
  if (request.url === 'https://api.github.com/user') return new Response(null, { status: 307, headers: { Location: 'https://unexpected.invalid/profile' } });
  return Response.json({ id: 123, login: 'unexpected-reader', type: 'User' });
}, async ({ calls, finish, req }) => {
  const response = await finish();
  assert.equal(new URL(response.headers.get('Location')).searchParams.get('github_login'), 'failed');
  assert.deepEqual(await (await req('/__test_failures')).json(), [{ event: 'github_oauth_failed', stage: 'profile_http', status: 307 }]);
  assert.deepEqual(calls, ['https://github.com/login/oauth/access_token', 'https://api.github.com/user']);
}));
