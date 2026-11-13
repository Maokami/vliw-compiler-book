import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { makeHandler } from '../app/worker.js';

const origin = 'https://vliw-compiler-book.moonlitwhale2.chatgpt.site';
const id = value => '00000000-0000-4000-8000-' + String(value).padStart(12, '0');
const stamp = '2026-10-01T00:00:00.000Z';
const anchor = { exact: '원문', prefix: '앞', suffix: '뒤', section: 'section-one', start: 1, end: 3 };
async function fixture(run) {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const DB = await mf.getD1Database('DB');
    const journal = JSON.parse(await readFile('drizzle/meta/_journal.json', 'utf8'));
    for (const entry of journal.entries) await DB.exec((await readFile('drizzle/' + entry.tag + '.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
    const handler = makeHandler();
    const req = query => handler(new Request(origin + '/api/feedback/export' + query), { DB });
    async function thread(value, deleted = false) {
      await DB.prepare('INSERT INTO threads(id,page,revision,anchor,kind,body,replacement,status,author_id,author_name,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)').bind(id(value), 'ch03-contract.html', 'revision-one', JSON.stringify(anchor), 'proposal', '비공개 삭제 전 본문', '제안 문장', 'open', 'private-author-key', '공개 이름', stamp, stamp, deleted ? '2026-10-02T00:00:00.000Z' : null).run();
    }
    async function reply(value, parent, deleted = false, body = '답글') {
      await DB.prepare('INSERT INTO replies(id,thread_id,body,author_id,author_name,created_at,updated_at,deleted_at) VALUES(?,?,?,?,?,?,?,?)').bind(id(value), id(parent), body, 'private-author-key', '공개 이름', stamp, null, deleted ? '2026-10-02T00:00:00.000Z' : null).run();
    }
    await run({ DB, req, thread, reply });
  } finally { await mf.dispose(); }
}

test('fixed production export path is public, paginates ties without omissions, and allowlists identity', () => fixture(async app => {
  await app.DB.prepare('INSERT INTO github_accounts(github_id,author_id,name,login) VALUES(?,?,?,?)').bind('secret-numeric-account', 'private-author-key', '공개 이름', 'public-login').run();
  await app.DB.prepare('INSERT INTO github_authors(author_id,github_id) VALUES(?,?)').bind('private-author-key', 'secret-numeric-account').run();
  for (const value of [1, 2, 3]) await app.thread(value, value === 2);
  for (const value of [10, 11, 12, 13, 14]) await app.reply(value, 1, value === 12);
  await app.reply(20, 2);
  let cursor = '', pages = [];
  do {
    const response = await app.req('?limit=2' + (cursor ? '&cursor=' + cursor : ''));
    assert.equal(response.status, 200);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    const page = await response.json(); pages.push(page); cursor = page.next_cursor;
    assert.ok(pages.length < 10);
  } while (cursor);
  assert.deepEqual(pages.map(page => page.thread.id), [id(1), id(1), id(1), id(2), id(3)]);
  assert.deepEqual(pages.flatMap(page => page.replies.map(reply => reply.id)), [10, 11, 12, 13, 14, 20].map(id));
  assert.deepEqual(pages.map(page => page.complete), [false, false, true, true, true]);
  assert.deepEqual(pages[0].thread.author, { display_name: '공개 이름', github_login: 'public-login' });
  assert.deepEqual(pages[0].thread.anchor, anchor);
  assert.equal(pages[0].thread.replacement, '제안 문장');
  assert.deepEqual(Object.keys(pages[3].thread).sort(), ['deleted_at', 'id', 'updated_at']);
  const deletedReply = pages.flatMap(page => page.replies).find(reply => reply.id === id(12));
  assert.deepEqual(Object.keys(deletedReply).sort(), ['deleted_at', 'id', 'updated_at']);
  assert.equal(pages[3].replies[0].body, '답글');
  const serialized = JSON.stringify(pages);
  for (const privateValue of ['private-author-key', 'secret-numeric-account', 'author_id', 'github_id', 'token_hash', 'email', 'session']) assert.ok(!serialized.includes(privateValue));
}));

test('reply byte budget creates continuation pages instead of silently truncating long threads', () => fixture(async app => {
  await app.thread(1);
  for (let value = 100; value < 150; value++) await app.reply(value, 1, false, '한'.repeat(6000));
  const ids = []; let cursor = '', count = 0;
  do {
    const response = await app.req('?limit=50' + (cursor ? '&cursor=' + cursor : ''));
    assert.equal(response.status, 200);
    const raw = await response.text(); assert.ok(new TextEncoder().encode(raw).length < 241000);
    const page = JSON.parse(raw); ids.push(...page.replies.map(reply => reply.id)); cursor = page.next_cursor;
    assert.ok(++count < 10);
  } while (cursor);
  assert.equal(ids.length, 50); assert.equal(new Set(ids).size, 50); assert.ok(count > 1);
}));

test('empty exports and malformed limit/cursor fail deterministically without authentication', () => fixture(async app => {
  assert.deepEqual(await (await app.req('')).json(), { schema_version: 1, thread: null, replies: [], complete: true, next_cursor: null });
  for (const query of ['?limit=', '?limit=0', '?limit=51', '?limit=-1', '?limit=1.5', '?limit=01', '?limit=1&limit=2', '?cursor=', '?cursor=bad', '?cursor=!!!', '?cursor=abc&cursor=def', '?page=ch03-contract.html']) assert.equal((await app.req(query)).status, 400, query);
  const future = Buffer.from(JSON.stringify([1, '2099-01-01T00:00:00.000Z', stamp, id(1), null, null, false])).toString('base64url');
  assert.equal((await app.req('?cursor=' + future)).status, 400);
  const absent = await makeHandler()(new Request(origin + '/api/feedback/export'), {});
  assert.equal(absent.status, 503);
}));
