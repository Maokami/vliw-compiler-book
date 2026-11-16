import test from 'node:test';
import assert from 'node:assert/strict';
import { Miniflare } from 'miniflare';
import { publishContent, activeContent } from '../app/content.js';
import { historyAPI, loadEdition, validEditionNotes } from '../app/content-history.js';
import { diffBlocks } from '../app/history-diff.js';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';

test('publication history retains the live baseline, deduplicates per chapter, and records reverts without changing notes', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'], r2Buckets: ['BUCKET'] });
  try {
    const DB = await mf.getD1Database('DB'), BUCKET = await mf.getR2Bucket('BUCKET'); await applyLocalMigrations(DB);
    const env = { DB, BUCKET, BOOK_PUBLISH_TOKEN: 'test-only' };
    const edition = (n, text, css = 'old', second = 'unchanged') => ({ source_commit: n.toString(16).padStart(40, '0'), sequence: n, revision: n.toString(16).padStart(64, '0'), pages: ['index.html', 'ch01-ilp.html'], assets: {
      '/course/index.html': '<title>머리말</title><meta content="' + n.toString(16).padStart(64, '0') + '"><article><p>' + second + '</p></article>',
      '/course/ch01-ilp.html': '<title>1장</title><meta content="' + n.toString(16).padStart(64, '0') + '"><article><p>' + text + '</p></article>', '/course/assets/course.css': css
    }});
    const old = edition(1, '예전 문장'), oldKey = 'releases/old.json';
    await BUCKET.put(oldKey, JSON.stringify(old));
    await DB.prepare('INSERT INTO content_state VALUES(?,?,?,?,?,?)').bind('current', oldKey, old.source_commit, old.revision, 1, '2026-11-14T00:00:00.000Z').run();
    await DB.prepare("INSERT INTO threads(id,page,revision,anchor,kind,body,author_id,author_name,created_at,updated_at) VALUES('keep','ch01-ilp.html',?,'{}','comment','남겨야 할 메모','reader','독자','then','then')").bind(old.revision).run();
    const post = (data, token = 'test-only') => publishContent(new Request('https://book.test/api/content/publish', { method: 'POST', headers: { Authorization: 'Bearer ' + token }, body: JSON.stringify(data) }), env);
    const read = async (path) => {
      const book = await activeContent(env, { assets: {}, pages: [], revision: '' });
      const response = await historyAPI(new Request('https://book.test' + path), env, book); return response.json();
    };
    assert.equal((await post(edition(2, '고친 문장'), 'wrong')).status, 403);
    assert.equal((await post(edition(2, '고친 문장'))).status, 200);
    const cssOnly = edition(3, '고친 문장', 'new CSS'); cssOnly.pages.reverse();
    assert.equal((await post(cssOnly)).status, 200);
    assert.deepEqual((await read('/api/content/history?page=ch01-ilp.html')).edition, { number: 2, latest: 2, is_latest: true });
    assert.deepEqual((await read('/api/content/history?page=ch01-ilp.html&at=' + edition(2).source_commit)).edition, { number: 2, latest: 2, is_latest: true });
    assert.equal((await post(edition(4, '고친 문장', 'new CSS', '다른 장의 수정'))).status, 200);
    let history = await read('/api/content/history?page=ch01-ilp.html');
    assert.deepEqual(history.versions.map(v => v.source_commit), [edition(2).source_commit, old.source_commit]);
    assert.deepEqual(history.edition, { number: 3, latest: 3, is_latest: true });
    assert.deepEqual(history.versions.map(v => v.edition_number), [2, 1], 'Other-chapter edits advance only the book number.');
    assert.deepEqual((await read('/api/content/history?page=ch01-ilp.html&at=' + old.source_commit)).edition, { number: 1, latest: 3, is_latest: false });
    assert.deepEqual((await read('/api/content/history?page=ch01-ilp.html&revision=' + old.revision)).edition, { number: 1, latest: 3, is_latest: false }, 'A stale current-page HTML revision must not claim to be latest.');
    assert.deepEqual((await read('/api/content/history?page=ch01-ilp.html&revision=' + 'f'.repeat(64))).edition, { number: null, latest: 3, is_latest: false });
    assert.equal(history.versions.at(-1).published_at, '2026-11-14T00:00:00.000Z');
    assert.equal((await loadEdition(env, old.source_commit)).assets['/course/ch01-ilp.html'], old.assets['/course/ch01-ilp.html']);
    assert.equal((await read('/api/content/original?page=ch01-ilp.html&revision=' + old.revision)).url, '/editions/' + old.source_commit + '/course/ch01-ilp.html');
    assert.equal((await read('/api/content/original?page=ch01-ilp.html&revision=' + 'f'.repeat(64))).url, null);
    assert.equal((await post(edition(5, '예전 문장', 'new CSS', '다른 장의 수정'))).status, 200);
    history = await read('/api/content/history?page=ch01-ilp.html');
    assert.deepEqual(history.versions.map(v => v.source_commit), [edition(5).source_commit, edition(2).source_commit, old.source_commit]);
    assert.deepEqual(history.versions.map(v => v.edition_number), [4, 2, 1]);
    assert.equal((await post(edition(5, '다르게 덮어쓰기'))).status, 409);
    const changedRevision = edition(5, '예전 문장');
    for (const key of ['/course/index.html', '/course/ch01-ilp.html']) changedRevision.assets[key] = changedRevision.assets[key].replace(changedRevision.revision, 'c'.repeat(64));
    changedRevision.revision = 'c'.repeat(64);
    assert.equal((await post(changedRevision)).status, 409);
    assert.equal((await DB.prepare("SELECT body FROM threads WHERE id='keep'").first()).body, '남겨야 할 메모');
    for (let n = 6; n <= 26; n++) assert.equal((await post(edition(n, '개정 ' + n))).status, 200);
    const first = await read('/api/content/history?page=ch01-ilp.html');
    const second = await read('/api/content/history?page=ch01-ilp.html&before=' + first.next);
    assert.equal(first.versions.length, 20);
    assert.equal(first.edition.number, 25);
    assert.deepEqual([...first.versions, ...second.versions].map(v => v.edition_number), [...Array.from({ length: 22 }, (_, i) => 25 - i), 2, 1]);
    assert.equal(new Set([...first.versions, ...second.versions].map(v => v.source_commit)).size, 24);
    assert.equal(second.next, null);
    for (const path of ['/api/content/history?page=../../secret.html', '/api/content/history?page=index.html&page=ch01-ilp.html', '/api/content/history?page=index.html&before=no', '/api/content/version?page=index.html&version=private', '/api/content/history?page=index.html&at=' + 'f'.repeat(40), '/api/content/history?page=index.html&revision=bad', '/api/content/history?page=index.html&revision=' + old.revision + '&at=' + old.source_commit]) {
      await assert.rejects(read(path), error => error instanceof Response && [400, 404].includes(error.status));
    }
  } finally { await mf.dispose(); }
});

test('public edition notes accept only bounded text and local reader feedback identities', () => {
  assert.equal(validEditionNotes(undefined), true);
  const value = { 'index.html': { content_hash: 'a'.repeat(64), summary: '도입 그림을 보완했다.', feedback: [{ id: '276ad375-7d33-410c-869b-5b6c6845e583', page: 'ch01-ilp.html' }] } };
  assert.equal(validEditionNotes(value), true);
  assert.equal(validEditionNotes({ 'index.html': { ...value['index.html'], url: 'https://example.com' } }), false);
  assert.equal(validEditionNotes({ 'index.html': { ...value['index.html'], summary: 'a'.repeat(601) } }), false);
});

test('paragraph diff preserves Korean replacements and limits expensive comparisons', () => {
  assert.deepEqual(diffBlocks(['문맥', '이전 문장', '끝'], ['문맥', '새 문장', '끝']), [
    { kind: 'same', text: '문맥' }, { kind: 'removed', text: '이전 문장' }, { kind: 'added', text: '새 문장' }, { kind: 'same', text: '끝' }
  ]);
  assert.equal(diffBlocks(Array(801).fill('a'), Array(801).fill('b')), null);
  assert.deepEqual(diffBlocks([], ['추가']), [{ kind: 'added', text: '추가' }]);
});
