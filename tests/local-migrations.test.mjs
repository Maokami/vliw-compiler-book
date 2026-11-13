import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { Miniflare } from 'miniflare';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';

test('preview upgrades old notes and author sessions without resetting them', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const db = await mf.getD1Database('DB');
    for (const file of ['0000_collaboration.sql', '0001_reader_sessions.sql', '0002_note_edits.sql']) {
      await db.exec((await readFile('drizzle/' + file, 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
    }
    await db.prepare("INSERT INTO sessions VALUES('old-hash','old-author','독자',9999999999)").run();
    await db.prepare("INSERT INTO threads(id,page,revision,anchor,kind,body,author_id,author_name,created_at,updated_at) VALUES('old-note','ch03-contract.html','old-revision','{}','comment','유지할 메모','old-author','독자','then','then')").run();
    await applyLocalMigrations(db);
    await applyLocalMigrations(db);
    assert.equal((await db.prepare("SELECT body FROM threads WHERE id='old-note'").first()).body, '유지할 메모');
    const session = await db.prepare("SELECT * FROM sessions WHERE token_hash='old-hash'").first();
    assert.equal(session.id, 'old-author');
    assert.equal(session.github_id, null);
    assert.ok(await db.prepare("SELECT name FROM sqlite_master WHERE name='github_accounts'").first());
  } finally { await mf.dispose(); }
});

test('preview can initialize an empty database', async () => {
  const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
  try {
    const db = await mf.getD1Database('DB');
    await applyLocalMigrations(db);
    assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM github_accounts').first()).n, 0);
    assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM content_state').first()).n, 0);
  } finally { await mf.dispose(); }
});
