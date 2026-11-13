import { Miniflare } from 'miniflare';
import { readFile } from 'node:fs/promises';
let bindings = {};
try {
  const values = await readFile('.dev.vars', 'utf8');
  bindings = Object.fromEntries(values.split('\n').filter(s => /^[A-Z_]+=/.test(s)).map(s => {
    const i = s.indexOf('='); return [s.slice(0, i), s.slice(i + 1).trim().replace(/^"(.*)"$/, '$1')];
  }));
} catch { /* No credentials required for public reading. */ }
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01',
  d1Databases: ['DB'], d1Persist: '.wrangler/state', port: 9160, bindings });
const db = await mf.getD1Database('DB');
const exists = await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='threads'").first();
if (!exists) await db.exec((await readFile('drizzle/0000_collaboration.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
const sessions = await db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='sessions'").first();
if (!sessions) await db.exec((await readFile('drizzle/0001_reader_sessions.sql', 'utf8')).replaceAll('\n', ' '));
const columns = (await db.prepare('PRAGMA table_info(replies)').all()).results;
if (!columns.some(c => c.name === 'updated_at')) await db.exec((await readFile('drizzle/0002_note_edits.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
console.log('Local preview: ' + await mf.ready);
process.on('SIGINT', async () => { await mf.dispose(); process.exit(0); });
