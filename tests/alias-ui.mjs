import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import assert from 'node:assert/strict';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';
// A chapter renamed by a content release, served by the built Worker: the old
// URL moves, old-name notes stay visible, and its history opens old editions.
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'], r2Buckets: ['BUCKET'], bindings: { BOOK_PUBLISH_TOKEN: 'local-test-only' } });
const db = await mf.getD1Database('DB'); await applyLocalMigrations(db);
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const origin = String(await mf.ready).replace(/\/$/, '');
const commits = ['a'.repeat(40), 'b'.repeat(40)], revisions = ['a'.repeat(64), 'b'.repeat(64)];
const html = (revision, title, text) => `<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>${title}</title><meta name="book-revision" content="${revision}"><link rel="stylesheet" href="/collab/collab.css"><script type="module" src="/collab/client.js"></script></head><body><main><article><h1>${title}</h1><h2 id="buffers">버퍼</h2><p>${text}</p></article></main></body></html>`;
try {
  for (const [i, [name, title, text]] of [['ch08-tiles.html', '8장 타일', '옛 번호의 타일 설명입니다.'], ['ch12-tiles.html', '12장 타일', '새 번호의 타일 설명입니다.']].entries()) {
    const assets = { '/course/index.html': html(revisions[i], '머리말', '차례'), ['/course/' + name]: html(revisions[i], title, text) };
    const response = await mf.dispatchFetch(origin + '/api/content/publish', { method: 'POST', headers: { Authorization: 'Bearer local-test-only', 'Content-Type': 'application/json' }, body: JSON.stringify({ source_commit: commits[i], sequence: i + 1, revision: revisions[i], pages: ['index.html', name], assets }) });
    assert.equal(response.status, 200, await response.text());
    if (i === 0) {
      const quote = '옛 번호의 타일 설명';
      await db.prepare('INSERT INTO threads(id,page,revision,anchor,kind,body,author_id,author_name,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)').bind('22222222-2222-4222-8222-222222222222', 'ch08-tiles.html', revisions[0], JSON.stringify({ exact: quote, prefix: '', suffix: '', section: 'buffers', start: 0, end: quote.length }), 'comment', '옛 이름에 남긴 메모', 'test-reader', '독자', '2026-11-14T00:00:00.000Z', '2026-11-14T00:00:00.000Z').run();
    }
  }
  const page = await browser.newPage(), errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.goto(origin + '/course/ch08-tiles.html#buffers');
  assert.equal(page.url(), origin + '/course/ch12-tiles.html#buffers', 'The old URL and its fragment move to the renamed chapter.');
  await page.getByText('새 번호의 타일 설명입니다.', { exact: true }).waitFor();
  await page.locator('.book-collab-toggle').click();
  const note = page.locator('.book-collab-thread').filter({ hasText: '옛 이름에 남긴 메모' });
  await note.waitFor();
  await page.getByRole('button', { name: '닫기', exact: true }).first().click();
  await page.getByRole('button', { name: '변경 이력', exact: true }).click();
  const previous = page.locator('.book-history-list li').nth(1);
  await previous.waitFor();
  assert.equal(await previous.getByRole('link', { name: '이 판 읽기', exact: true }).getAttribute('href'), '/editions/' + commits[0] + '/course/ch08-tiles.html');
  await previous.getByRole('button', { name: '현재 판과 비교', exact: true }).click();
  await page.locator('.book-history-diff.removed').filter({ hasText: '옛 번호의 타일 설명입니다.' }).waitFor();
  await page.locator('.book-history-diff.added').filter({ hasText: '새 번호의 타일 설명입니다.' }).waitFor();
  await previous.getByRole('link', { name: '이 판 읽기', exact: true }).click();
  await page.waitForURL('**/editions/' + commits[0] + '/course/ch08-tiles.html');
  await page.getByText('옛 번호의 타일 설명입니다.', { exact: true }).waitFor();
  await page.getByRole('link', { name: '현재 판으로', exact: true }).click();
  await page.waitForURL('**/course/ch12-tiles.html');
  await page.locator('.book-collab-toggle').click();
  await note.getByRole('button', { name: '작성 당시 판 보기', exact: true }).click();
  await page.waitForURL('**/editions/' + commits[0] + '/course/ch08-tiles.html');
  assert.deepEqual(errors, []);
  console.log('Renamed chapter: old URL redirect, old-name notes, history comparison and archived old-name editions passed.');
} finally { await browser.close(); await mf.dispose(); }
