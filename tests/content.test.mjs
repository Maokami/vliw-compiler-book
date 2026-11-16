import test from 'node:test';
import assert from 'node:assert/strict';
import { Miniflare } from 'miniflare';
import { readFile } from 'node:fs/promises';
import { activeContent, publishContent } from '../app/content.js';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';
test('signed content releases persist, preserve app assets, and reject older commits', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'], r2Buckets: ['BUCKET'] });
  try {
    const DB = await mf.getD1Database('DB'), BUCKET = await mf.getR2Bucket('BUCKET');
    await applyLocalMigrations(DB);
    const env = { DB, BUCKET, BOOK_PUBLISH_TOKEN: 'test-only-key' }, revision = 'a'.repeat(64);
    const data = { source_commit: 'b'.repeat(40), sequence: 2, revision, pages: ['index.html'], assets: { '/course/index.html': '<article>' + revision + '</article>' } };
    const request = (data, token) => new Request('https://book.test/api/content/publish', { method: 'POST', headers: { Authorization: 'Bearer ' + token }, body: JSON.stringify(data) });
    assert.equal((await publishContent(request(data, 'wrong'), env)).status, 403);
    assert.equal((await publishContent(request({ ...data, assets: { '/api/evil': 'x' } }, 'test-only-key'), env)).status, 400);
    assert.equal((await publishContent(request(data, 'test-only-key'), env)).status, 200);
    const book = await activeContent(env, { assets: { '/collab/client.js': 'preserved application' }, revision: 'old', pages: [] });
    assert.equal(book.revision, revision); assert.equal(book.assets['/collab/client.js'], 'preserved application'); assert.equal(book.assets['/course/index.html'], data.assets['/course/index.html']);
    assert.equal((await publishContent(request({ ...data, sequence: 1 }, 'test-only-key'), env)).status, 409);
    assert.equal((await activeContent(env, { assets: {}, revision: '', pages: [] })).source_commit, data.source_commit);
  } finally { await mf.dispose(); }
});
