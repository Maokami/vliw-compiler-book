import { readFile } from 'node:fs/promises';

export async function applyLocalMigrations(db) {
  async function table(name) {
    return !!await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name=?").bind(name).first();
  }
  async function column(tableName, name) {
    return (await db.prepare(`PRAGMA table_info(${tableName})`).all()).results.some(c => c.name === name);
  }
  async function apply(file) {
    const source = await readFile(new URL('../drizzle/' + file, import.meta.url), 'utf8');
    await db.batch(source.split('--> statement-breakpoint').map(s => s.trim()).filter(Boolean).map(sql => db.prepare(sql)));
  }
  // The preview predates migration tracking. Inspect its existing schema and
  // upgrade additively; never reset the persistent notes to apply a new schema.
  if (!await table('threads')) await apply('0000_collaboration.sql');
  if (!await table('sessions')) await apply('0001_reader_sessions.sql');
  if (!await column('replies', 'updated_at')) await apply('0002_note_edits.sql');
  if (!await table('content_state')) await apply('0003_content_releases.sql');
  if (!await column('sessions', 'github_id')) await apply('0004_github_auth.sql');
  if (!await table('content_releases')) await apply('0005_content_history.sql');
}
