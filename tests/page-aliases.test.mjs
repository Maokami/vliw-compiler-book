import test from 'node:test';
import assert from 'node:assert/strict';
import { Miniflare } from 'miniflare';
import { makeHandler } from '../app/worker.js';
import { PAGE_ALIASES, pageNames, movedPage } from '../app/page-aliases.js';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';
import corpus from '../build/corpus.json' with { type: 'json' };

test('the alias table names each renamed chapter once and only one of its files is live', () => {
  const live = new Set(corpus.sections.map(s => s.page)), names = PAGE_ALIASES.flatMap(a => [a.from, a.to]);
  assert.ok(PAGE_ALIASES.length);
  assert.equal(new Set(names).size, names.length, 'A file name belongs to one rename only.');
  for (const { from, to } of PAGE_ALIASES) {
    for (const name of [from, to]) assert.match(name, /^[A-Za-z0-9_-]+\.html$/);
    // Both live keeps the two pages apart (alias inactive); neither live is a typo.
    assert.equal(Number(live.has(from)) + Number(live.has(to)), 1, `${from} → ${to} needs exactly one live file`);
  }
});

test('page names merge only while one name of a rename is live', async () => {
  const aliases = [{ from: 'old.html', to: 'new.html' }];
  assert.deepEqual(await pageNames('old.html', ['old.html'], null, aliases), ['old.html', 'new.html']);
  assert.deepEqual(await pageNames('new.html', ['new.html'], null, aliases), ['new.html', 'old.html']);
  assert.deepEqual(await pageNames('old.html', ['new.html'], null, aliases), ['old.html', 'new.html'], 'An archived old-name page reads the renamed chapter.');
  assert.deepEqual(await pageNames('new.html', ['old.html'], null, aliases), ['new.html'], 'An unpublished new name stays separate.');
  assert.deepEqual(await pageNames('new.html', ['old.html', 'new.html'], null, aliases), ['new.html']);
  assert.deepEqual(await pageNames('other.html', ['old.html'], null, aliases), ['other.html']);
  assert.deepEqual(await pageNames('c.html', ['c.html'], null, [{ from: 'a.html', to: 'b.html' }, { from: 'b.html', to: 'c.html' }]), ['c.html', 'b.html', 'a.html']);
  assert.equal(await movedPage('old.html', ['old.html'], null, aliases), null);
  assert.equal(await movedPage('new.html', ['old.html'], null, aliases), null, 'An unpublished new name must not redirect.');
  assert.equal(await movedPage('old.html', ['new.html'], null, aliases), 'new.html');
  assert.equal(await movedPage('old.html', ['old.html', 'new.html'], null, aliases), null);
});

test('renamed chapters keep notes, edition history and old URLs; nothing changes until the new file is published', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'], r2Buckets: ['BUCKET'] });
  try {
    const DB = await mf.getD1Database('DB'), BUCKET = await mf.getR2Bucket('BUCKET'); await applyLocalMigrations(DB);
    const env = { DB, BUCKET, BOOK_PUBLISH_TOKEN: 'test-only' }, origin = 'https://book.test';
    const aliased = makeHandler(), plain = makeHandler({ aliases: [] });
    const req = (path, { method = 'GET', body, cookie = '', handler = aliased } = {}) => handler(new Request(origin + path, { method, headers: { Cookie: cookie, Origin: origin, 'Content-Type': 'application/json', Authorization: 'Bearer test-only' }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) }), env);
    const get = async path => (await req(path)).json();
    const commit = n => n.toString(16).padStart(40, '0'), rev = n => n.toString(16).padStart(64, '0');
    const html = (n, text) => `<html><head><title>${text}</title><meta name="book-revision" content="${rev(n)}"></head><body><article><p>${text}</p></article></body></html>`;
    const publish = async (n, chapters) => {
      const assets = { '/course/index.html': html(n, '머리말') };
      for (const [name, text] of Object.entries(chapters)) assets['/course/' + name] = html(n, text);
      const response = await req('/api/content/publish', { method: 'POST', body: { source_commit: commit(n), sequence: n, revision: rev(n), pages: ['index.html', ...Object.keys(chapters)], assets } });
      assert.equal(response.status, 200, await response.text());
    };
    const before = { 'ch01-ilp.html': '1장', 'ch08-tiles.html': '8장 타일', 'ch11-sota.html': '11장 현황', 'apC-regions.html': '부록 C 영역' };
    const after = { 'ch01-ilp.html': '1장', 'ch12-tiles.html': '12장 타일', 'ch15-sota.html': '15장 현황', 'ch08-regions.html': '8장 영역' };
    // Percent-encoded spellings of old names, and the plain URL each one means.
    const encoded = { '/course/ch08%2Dtiles.html': '/course/ch08-tiles.html', '/course/ch08-tiles%2Ehtml': '/course/ch08-tiles.html',
      '/course/apC%2Dregions.html': '/course/apC-regions.html' };
    const threadIds = async page => (await get('/api/threads?page=' + page)).threads.map(t => t.id);
    const historyOf = async page => (await get('/api/content/history?page=' + page)).versions.map(v => [v.source_commit, v.page]);
    let response;

    // Edition 1 uses the old names; a reader note and reply are stored under the old name.
    await publish(1, before);
    await DB.batch([
      DB.prepare("INSERT INTO threads(id,page,revision,anchor,kind,body,author_id,author_name,created_at,updated_at) VALUES('old-note','ch08-tiles.html',?,'{\"exact\":\"8장\"}','comment','옛 이름의 메모','reader','독자','2026-11-14T00:00:00.000Z','2026-11-14T00:00:00.000Z')").bind(rev(1)),
      DB.prepare("INSERT INTO replies(id,thread_id,body,author_id,author_name,created_at) VALUES('old-reply','old-note','옛 답글','reader','독자','2026-11-14T00:01:00.000Z')")
    ]);
    // Before the switch the alias table must not change any response.
    for (const path of ['/course/ch08-tiles.html', '/course/ch12-tiles.html', '/course/ch12-tiles', '/course/ch15-sota.html', '/api/threads?page=ch08-tiles.html', '/api/threads?page=ch12-tiles.html',
      '/api/content/history?page=ch08-tiles.html', '/api/content/history?page=ch12-tiles.html', '/api/content/original?page=ch08-tiles.html&revision=' + rev(1),
      '/api/content/version?page=ch08-tiles.html&version=' + commit(1), '/api/content/version?page=ch12-tiles.html&version=' + commit(1), ...Object.keys(encoded)]) {
      const [a, b] = [await req(path), await req(path, { handler: plain })];
      assert.deepEqual([a.status, a.headers.get('Location'), await a.text()], [b.status, b.headers.get('Location'), await b.text()], path);
    }
    assert.equal((await req('/course/ch08-tiles.html')).status, 200);
    assert.equal((await req('/course/ch12-tiles.html')).headers.get('Location'), null);
    for (const [path, plainPath] of Object.entries(encoded)) {
      const [a, b] = [await req(path), await req(plainPath)];
      assert.deepEqual([a.status, a.headers.get('Location'), await a.text()], [200, null, await b.text()], path + ' serves the page its plain URL serves.');
    }
    // A malformed %-escape names no page: 404, not a server error.
    for (const path of ['/course/ch08%2-tiles.html', '/course/%E0%A4%A.html', '/editions/' + commit(1) + '/course/ch08%-tiles.html'])
      assert.equal((await req(path)).status, 404, path);
    // The path is decoded once: %252D becomes the literal name "ch08%2Dtiles.html", which no file has.
    const twice = '/course/ch08%252Dtiles.html';
    response = await req(twice);
    assert.deepEqual([response.status, response.headers.get('Location')], [404, null], twice + ' is decoded once, before the switch');

    // Edition 2 renames the files. Old URLs move; archived URLs keep their names.
    // The redirect comes before the asset lookup, so an old file still embedded
    // in a Worker built before the switch is not served.
    await publish(2, after);
    response = await req('/course/ch08-tiles.html');
    assert.equal(response.status, 301);
    assert.equal(response.headers.get('Location'), origin + '/course/ch12-tiles.html');
    assert.equal(response.headers.get('Cache-Control'), 'no-store', 'A revert must be able to undo the redirect.');
    assert.equal((await req('/course/ch08-tiles?note=old-note')).headers.get('Location'), origin + '/course/ch12-tiles.html?note=old-note');
    // Encoding the old name does not skip the redirect and reach its embedded file.
    for (const [path, to] of [['/course/ch08%2Dtiles.html', 'ch12-tiles.html'], ['/course/ch08-tiles%2Ehtml', 'ch12-tiles.html'], ['/course/apC%2Dregions.html', 'ch08-regions.html']]) {
      response = await req(path);
      assert.deepEqual([response.status, response.headers.get('Location'), response.headers.get('Cache-Control')], [301, origin + '/course/' + to, 'no-store'], path);
    }
    // Decoding twice would read ch08-tiles.html and redirect; decoded once the name is ch08%2Dtiles, so no move and no file.
    for (const path of [twice, '/editions/' + commit(1) + twice]) {
      response = await req(path);
      assert.deepEqual([response.status, response.headers.get('Location')], [404, null], path + ' is decoded once, after the switch');
    }
    response = await req('/course/ch11-sota.html', { method: 'HEAD' });
    assert.deepEqual([response.status, response.headers.get('Location')], [301, origin + '/course/ch15-sota.html']);
    assert.match(await (await req('/course/ch12-tiles.html')).text(), /12장 타일/);
    response = await req('/editions/' + commit(1) + '/course/ch08-tiles.html');
    assert.equal(response.status, 200); assert.match(await response.text(), /8장 타일/);
    assert.equal((await req('/editions/' + commit(1) + '/course/ch12-tiles.html')).status, 404);

    // Notes: old-name notes appear on the new page, and new notes and replies can be added.
    assert.deepEqual(await threadIds('ch12-tiles.html'), ['old-note']);
    assert.deepEqual(await get('/api/threads?page=ch08-tiles.html'), await get('/api/threads?page=ch12-tiles.html'), 'A tab opened before the switch reads the same list.');
    const cookie = (await req('/api/session', { method: 'POST', body: { name: '독자2' } })).headers.get('Set-Cookie').split(';')[0];
    const note = { page: 'ch12-tiles.html', revision: rev(2), anchor: { exact: '12장', prefix: '', suffix: '', start: 0, end: 3, section: '' }, kind: 'comment', body: '새 이름의 메모' };
    response = await req('/api/threads', { method: 'POST', body: note, cookie }); assert.equal(response.status, 201);
    const newNote = (await response.json()).id;
    assert.equal((await req('/api/threads', { method: 'POST', body: { ...note, page: 'ch08-tiles.html' }, cookie })).status, 400);
    assert.equal((await req('/api/threads/old-note/replies', { method: 'POST', body: { body: '새 이름에서 단 답글' }, cookie })).status, 201);
    let threads = (await get('/api/threads?page=ch12-tiles.html')).threads;
    assert.deepEqual(threads.map(t => [t.id, t.page]), [['old-note', 'ch08-tiles.html'], [newNote, 'ch12-tiles.html']]);
    assert.deepEqual(threads[0].replies.map(r => r.body), ['옛 답글', '새 이름에서 단 답글']);
    assert.equal((await DB.prepare("SELECT page FROM threads WHERE id='old-note'").first()).page, 'ch08-tiles.html', 'Stored notes are not rewritten.');
    assert.deepEqual(await threadIds('ch01-ilp.html'), []);

    // History: the new name lists the old-name editions, which open with their old file names.
    assert.deepEqual(await historyOf('ch12-tiles.html'), [[commit(2), 'ch12-tiles.html'], [commit(1), 'ch08-tiles.html']]);
    assert.deepEqual((await DB.prepare('SELECT source_commit,page FROM content_page_versions WHERE page LIKE ? ORDER BY source_commit').bind('ch%-tiles.html').all()).results,
      [{ source_commit: commit(1), page: 'ch08-tiles.html' }, { source_commit: commit(2), page: 'ch12-tiles.html' }], 'Each edition is recorded under the file name it published.');
    const original = (await get('/api/content/original?page=ch12-tiles.html&revision=' + rev(1))).url;
    assert.equal(original, '/editions/' + commit(1) + '/course/ch08-tiles.html');
    assert.equal((await req(original)).status, 200);
    assert.equal((await get('/api/content/original?page=ch12-tiles.html&revision=' + rev(2))).url, '/editions/' + commit(2) + '/course/ch12-tiles.html');
    assert.match((await get('/api/content/version?page=ch12-tiles.html&version=' + commit(1))).article, /8장 타일/);
    assert.match((await get('/api/content/version?page=ch12-tiles.html&version=' + commit(2))).article, /12장 타일/);

    // A revert (edition 3 = edition 1) keeps every note and sends the new URL back.
    await publish(3, before);
    assert.match(await (await req('/course/ch08-tiles.html')).text(), /8장 타일/);
    assert.equal((await req('/course/ch12-tiles.html')).headers.get('Location'), origin + '/course/ch08-tiles.html');
    assert.equal((await req('/course/ch15-sota.html')).headers.get('Location'), origin + '/course/ch11-sota.html');
    assert.deepEqual(await threadIds('ch08-tiles.html'), ['old-note', newNote]);
    assert.deepEqual(await historyOf('ch08-tiles.html'), [[commit(3), 'ch08-tiles.html'], [commit(2), 'ch12-tiles.html'], [commit(1), 'ch08-tiles.html']]);
    assert.equal((await get('/api/content/original?page=ch08-tiles.html&revision=' + rev(2))).url, '/editions/' + commit(2) + '/course/ch12-tiles.html');
    assert.match((await get('/api/content/version?page=ch08-tiles.html&version=' + commit(2))).article, /12장 타일/);

    // If both files are live they are two pages: no redirect and no merging.
    await publish(4, { ...before, 'ch12-tiles.html': '12장 타일' });
    assert.equal((await req('/course/ch08-tiles.html')).status, 200);
    assert.equal((await req('/course/ch12-tiles.html')).status, 200);
    assert.deepEqual(await threadIds('ch12-tiles.html'), [newNote]);
    assert.deepEqual(await threadIds('ch08-tiles.html'), ['old-note']);
    assert.deepEqual(await historyOf('ch12-tiles.html'), [[commit(2), 'ch12-tiles.html']]);
    // Once only the new file is live again, an edition that had both names is listed once.
    await publish(5, after);
    assert.deepEqual(await historyOf('ch12-tiles.html'), [[commit(4), 'ch12-tiles.html'], [commit(3), 'ch08-tiles.html'], [commit(2), 'ch12-tiles.html'], [commit(1), 'ch08-tiles.html']]);
  } finally { await mf.dispose(); }
});
