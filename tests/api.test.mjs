import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { generateKeyPair, exportJWK, createLocalJWKSet, SignJWT } from 'jose';
import { authenticate, authReady, makeHandler, allowance, retrieve } from '../app/worker.js';
import corpus from '../build/corpus.json' with { type: 'json' };

const tenant = '11111111-1111-4111-8111-111111111111';
const client = '22222222-2222-4222-8222-222222222222';
const settings = { MS_TENANT_ID: tenant, MS_CLIENT_ID: client, MS_API_AUDIENCE: client, MS_API_SCOPE: `api://${client}/access_as_user` };
test('Microsoft access tokens: signature, tenant, audience, client, expiry and delegated scope are enforced', async () => {
  assert.equal(authReady({}), false);
  const { privateKey, publicKey } = await generateKeyPair('RS256');
  const jwk = await exportJWK(publicKey); jwk.kid = 'test';
  const keys = createLocalJWKSet({ keys: [jwk] });
  const claims = { tid: tenant, oid: 'object-1', name: '테스트', scp: 'access_as_user', azp: client };
  async function signed(extra = {}, aud = client, exp = '5m') {
    return new SignJWT({ ...claims, ...extra }).setProtectedHeader({ alg: 'RS256', kid: 'test' }).setIssuedAt().setIssuer(`https://login.microsoftonline.com/${tenant}/v2.0`).setAudience(aud).setExpirationTime(exp).sign(privateKey);
  }
  async function check(value) { return authenticate(new Request('https://book.test/api/me', { headers: { Authorization: 'Bearer ' + value } }), settings, keys); }
  assert.equal((await check(await signed())).id, tenant + ':object-1');
  for (const value of [await signed({ tid: client }), await signed({}, tenant), await signed({ azp: tenant }), await signed({ scp: 'User.Read' }), await signed({}, client, '-1m'), 'forged']) {
    await assert.rejects(check(value), e => e instanceof Response && [401, 403].includes(e.status));
  }
  await assert.rejects(authenticate(new Request('https://book.test/api/me'), settings, keys), e => e.status === 401);
});
test('persistent discussions, replies, reviewer-only transitions and AI requests', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const DB = await mf.getD1Database('DB');
    await DB.exec((await readFile('drizzle/0000_collaboration.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
    const env = { ...settings, DB, ANTHROPIC_API_KEY: 'server-only-key' };
    const user = { id: tenant + ':person', name: '동료', reviewer: false };
    let aiCalls = 0;
    const handler = makeHandler({ auth: async req => {
      if (!req.headers.has('Authorization')) throw new Response('login', { status: 401 });
      return { ...user, reviewer: req.headers.get('Authorization') === 'Bearer reviewer' };
    }, upstream: async (url, options) => {
      aiCalls++; assert.equal(url, 'https://api.anthropic.com/v1/messages');
      assert.equal(options.headers['x-api-key'], 'server-only-key');
      const payload = JSON.parse(options.body); assert.equal(payload.messages.length, 1);
      assert.ok(JSON.parse(payload.messages[0].content).sources.length);
      return Response.json({ content: [{ type: 'text', text: '결과가 기록되는 시각을 구분한다. [S1]' }] });
    } });
    const anchor = { exact: 'EQ 모델', prefix: '', suffix: '', start: 1, end: 6, section: 'eq-leq' };
    const data = { page: 'ch03-contract.html', revision: corpus.revision, anchor, kind: 'proposal', body: '이해하기 쉽게', replacement: '정확한 시각에 기록하는 모델' };
    async function req(path, method = 'GET', value, role = 'member', origin = 'https://book.test') {
      return handler(new Request('https://book.test' + path, { method,
        headers: { ...(role ? { Authorization: 'Bearer ' + role } : {}), Origin: origin, 'Content-Type': 'application/json' },
        ...(value === undefined ? {} : { body: JSON.stringify(value) }) }), env);
    }
    assert.equal((await req('/api/threads?page=ch03-contract.html', 'GET', undefined, '')).status, 401);
    assert.equal((await req('/api/threads', 'POST', data, 'member', 'https://other.test')).status, 403);
    assert.equal((await req('/api/threads', 'POST', { ...data, revision: 'old' })).status, 400);
    assert.equal((await req('/api/threads', 'POST', { ...data, body: 'x'.repeat(21000) })).status, 413);
    const created = await req('/api/threads', 'POST', data); assert.equal(created.status, 201);
    const { id } = await created.json();
    assert.equal((await req(`/api/threads/${id}/replies`, 'POST', { body: '이 설명이 좋겠습니다.' })).status, 201);
    assert.equal((await req(`/api/threads/${id}`, 'PATCH', { status: 'accepted' })).status, 403);
    assert.equal((await req(`/api/threads/${id}`, 'PATCH', { status: 'accepted' }, 'reviewer')).status, 200);
    const listed = await (await req('/api/threads?page=ch03-contract.html')).json();
    assert.equal(listed.threads[0].replies[0].body, '이 설명이 좋겠습니다.');
    assert.equal(listed.threads[0].status, 'accepted');
    assert.equal((await req('/api/proposals/export')).status, 403);
    assert.equal((await (await req('/api/proposals/export', 'GET', undefined, 'reviewer')).json()).proposals.length, 1);
    const asked = await req('/api/ask', 'POST', { ...data, question: '왜 정확한 시각이 중요한가?' });
    assert.equal(asked.status, 200); assert.equal(aiCalls, 1);
    assert.equal((await asked.json()).sources.length, 6);
    assert.equal((await allowance(DB, 'test-limit', 1)), true);
    assert.equal((await allowance(DB, 'test-limit', 1)), false);
    assert.ok(retrieve('ch03-contract.html', 'EQ LEQ', '레지스터')[0].page.startsWith('ch'));
    assert.ok(retrieve('ch03-contract.html', 'latency toy', '레지스터').every(s => !/^\d{2}-/.test(s.page)));
  } finally { await mf.dispose(); }
});
test('public reading works without credentials; team APIs fail closed when unconfigured', async () => {
  const handler = makeHandler();
  const page = await handler(new Request('https://book.test/course/ch03-contract'), {});
  assert.equal(page.status, 200); assert.match(await page.text(), /book-revision/);
  assert.equal((await handler(new Request('https://book.test/api/threads?page=ch03-contract.html'), {})).status, 503);
  const config = await (await handler(new Request('https://book.test/api/config'), {})).json();
  assert.equal(config.authReady, false); assert.equal(config.aiReady, false);
  assert.ok(!JSON.stringify(config).includes('ANTHROPIC_API_KEY'));
});
