import { Miniflare } from 'miniflare';
import { readFile } from 'node:fs/promises';
import { applyLocalMigrations } from './local_migrations.ts';

let bindings: Record<string, string> = {};
try {
  const values = await readFile('.dev.vars', 'utf8');
  bindings = Object.fromEntries(values.split('\n').filter(s => /^[A-Z_]+=/.test(s)).map((s): [string, string] => {
    const i = s.indexOf('=');
    return [s.slice(0, i), s.slice(i + 1).trim().replace(/^"(.*)"$/, '$1')];
  }));
} catch { /* No credentials required for public reading. */ }
const mf = new Miniflare({
  modules: true,
  scriptPath: 'dist/server/index.js',
  compatibilityDate: '2026-07-01',
  d1Databases: ['DB'],
  d1Persist: '.wrangler/state',
  port: 9160,
  bindings,
});
const db = await mf.getD1Database('DB');
await applyLocalMigrations(db);
console.log('Local preview: ' + String(await mf.ready));
process.on('SIGINT', async () => { await mf.dispose(); process.exit(0); });
