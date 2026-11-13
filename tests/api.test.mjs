import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { makeHandler, allowance } from '../app/worker.js';
import corpus from '../build/corpus.json' with { type: 'json' };

test('open reading, named browser sessions, comments, replies, proposals and author edits', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const DB = await mf.getD1Database('DB');
    for (const file of ['0000_collaboration.sql', '0001_reader_sessions.sql', '0002_note_edits.sql', '0004_github_auth.sql']) await DB.exec((await readFile('drizzle/' + file, 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
    const handler = makeHandler(), env = { DB };
    async function req(path, method = 'GET', value, cookie = '', origin = 'https://book.test') {
      return handler(new Request('https://book.test' + path, { method, headers: { Cookie: cookie, Origin: origin, 'Content-Type': 'application/json' }, ...(value === undefined ? {} : { body: JSON.stringify(value) }) }), env);
    }
    const anchor = { exact: 'EQ 모델', prefix: '', suffix: '', start: 1, end: 6, section: 'eq-leq' };
    const data = { page: 'ch03-contract.html', revision: corpus.revision, anchor, kind: 'proposal', body: '이해하기 쉽게', replacement: '정확한 시각에 기록하는 모델' };
    assert.equal((await req('/api/threads?page=ch03-contract.html')).status, 200);
    assert.equal((await req('/api/me')).status, 200);
    assert.equal(await (await req('/api/me')).json(), null);
    assert.equal((await req('/api/threads', 'POST', data)).status, 401);
    assert.equal((await req('/api/session', 'POST', { name: '작성자' }, '', 'https://other.test')).status, 403);
    assert.equal((await req('/api/session', 'POST', { name: '' })).status, 400);
    const session = await req('/api/session', 'POST', { name: '작성자' }); assert.equal(session.status, 201);
    const cookie = session.headers.get('Set-Cookie').split(';')[0];
    assert.match(session.headers.get('Set-Cookie'), /HttpOnly; SameSite=Lax/);
    assert.match(session.headers.get('Set-Cookie'), /Secure/);
    assert.equal((await (await req('/api/me', 'GET', undefined, cookie)).json()).name, '작성자');
    assert.equal(await (await req('/api/me', 'GET', undefined, '__Host-book-reader=' + 'a'.repeat(64))).json(), null);
    const stored = await DB.prepare('SELECT token_hash FROM sessions LIMIT 1').first();
    assert.notEqual(stored.token_hash, cookie.split('=')[1]);
    assert.equal((await req('/api/threads', 'POST', { ...data, revision: 'old' }, cookie)).status, 400);
    assert.equal((await req('/api/threads', 'POST', { ...data, body: 'x'.repeat(21000) }, cookie)).status, 413);
    const created = await req('/api/threads', 'POST', data, cookie); assert.equal(created.status, 201);
    const { id } = await created.json();
    assert.equal((await req(`/api/threads/${id}/replies`, 'POST', { body: '이 설명이 좋겠습니다.' }, cookie)).status, 201);
    const initial = (await (await req('/api/threads?page=ch03-contract.html')).json()).threads[0];
    assert.equal((await req(`/api/threads/${id}`, 'PATCH', { body: '고친 이유', replacement: '고친 제안', expected_updated_at: initial.updated_at }, cookie)).status, 200);
    assert.equal((await req(`/api/threads/${id}`, 'PATCH', { body: '덮어쓰기', replacement: '옛 제안', expected_updated_at: initial.updated_at }, cookie)).status, 409);
    const listed = await (await req('/api/threads?page=ch03-contract.html')).json();
    assert.equal(listed.threads[0].replies[0].body, '이 설명이 좋겠습니다.');
    assert.equal((await (await req('/api/proposals/export')).json()).proposals.length, 1);
    assert.equal((await allowance(DB, 'test-limit', 1)), true);
    assert.equal((await allowance(DB, 'test-limit', 1)), false);
    const reply = listed.threads[0].replies[0];
    assert.equal((await req('/api/replies/' + reply.id, 'PATCH', { body: '고친 답글', expected_updated_at: reply.updated_at || reply.created_at }, cookie)).status, 200);
    const oldId = (await (await req('/api/me', 'GET', undefined, cookie)).json()).id;
    const rename = await req('/api/session', 'POST', { name: '바꾼 이름' }, cookie);
    assert.equal((await rename.json()).id, oldId);
    const second = await req('/api/session', 'POST', { name: '다른 작성자' });
    const secondCookie = second.headers.get('Set-Cookie').split(';')[0];
    assert.equal((await req(`/api/threads/${id}`, 'DELETE', undefined, secondCookie)).status, 403);
    assert.equal((await req('/api/replies/' + reply.id, 'PATCH', { body: '남의 답글 수정', expected_updated_at: reply.created_at }, secondCookie)).status, 403);
    assert.equal((await req(`/api/threads/${id}`, 'DELETE', undefined, cookie)).status, 200);
    assert.equal((await (await req('/api/threads?page=ch03-contract.html')).json()).threads.length, 0);
    const another = await (await req('/api/threads', 'POST', data, cookie)).json();
    await req(`/api/threads/${another.id}/replies`, 'POST', { body: '다른 독자의 대화' }, secondCookie);
    assert.equal((await req(`/api/threads/${another.id}`, 'DELETE', undefined, cookie)).status, 200);
    const retained = (await (await req('/api/threads?page=ch03-contract.html')).json()).threads;
    assert.equal(retained[0].body, ''); assert.ok(retained[0].deleted_at);
    assert.equal(retained[0].replies[0].body, '다른 독자의 대화');
    assert.equal((await req('/api/replies/' + retained[0].replies[0].id, 'DELETE', undefined, secondCookie)).status, 200);
    assert.equal((await (await req('/api/threads?page=ch03-contract.html')).json()).threads.length, 0);
    await DB.prepare('UPDATE sessions SET expires_at=0').run();
    assert.equal(await (await req('/api/me', 'GET', undefined, cookie)).json(), null);
  } finally { await mf.dispose(); }
});
test('public reading needs no credentials; AI endpoint has been removed', async () => {
  const handler = makeHandler();
  const page = await handler(new Request('https://book.test/course/ch03-contract'), {});
  assert.equal(page.status, 200); assert.match(await page.text(), /book-revision/);
  const config = await (await handler(new Request('https://book.test/api/config'), {})).json();
  assert.equal(config.mode, 'open'); assert.equal(config.commentsReady, false);
  assert.ok(!JSON.stringify(config).includes('API_KEY'));
});
