import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'], r2Buckets: ['BUCKET'], bindings: { BOOK_PUBLISH_TOKEN: 'local-test-only' } });
const db = await mf.getD1Database('DB'); await applyLocalMigrations(db);
const sourceAssets = JSON.parse(await readFile('build/assets.json', 'utf8')), corpus = JSON.parse(await readFile('build/corpus.json', 'utf8'));
const pages = [...new Set(corpus.sections.map(s => s.page))];
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const origin = String(await mf.ready).replace(/\/$/, '');
const evidence = [], oldCommit = 'a'.repeat(40), newCommit = 'b'.repeat(40);
const noteId = '11111111-1111-4111-8111-111111111111';
try {
  await mkdir('build/qa', { recursive: true });
  for (const [sequence, commit, revision] of [[1, oldCommit, 'a'.repeat(64)], [2, newCommit, 'b'.repeat(64)]]) {
    const assets = Object.fromEntries(Object.entries(sourceAssets).filter(([p]) => p.startsWith('/course/')).map(([p, s]) => [p, s.replaceAll(corpus.revision, revision)]));
    if (sequence === 1) {
      assets['/course/ch01-ilp.html'] = assets['/course/ch01-ilp.html'].replace(/<p>프로그램의 연산 가운데[\s\S]*?<\/p>/, '<p>이전 판의 설명입니다.</p>');
      assets['/course/assets/course.js'] += '\nwindow.__editionAsset = "archived";';
    }
    const notes = sequence === 2 ? { 'ch01-ilp.html': { content_hash: createHash('sha256').update(assets['/course/ch01-ilp.html'].match(/<article\b[^>]*>[\s\S]*?<\/article>/)[0]).digest('hex'), summary: '도입 설명을 보완했다.', feedback: [{ page: 'ch01-ilp.html', id: noteId }] } } : undefined;
    const response = await mf.dispatchFetch(origin + '/api/content/publish', { method: 'POST', headers: { Authorization: 'Bearer local-test-only', 'Content-Type': 'application/json' }, body: JSON.stringify({ source_commit: commit, sequence, revision, pages, assets, notes }) });
    assert.equal(response.status, 200, await response.text());
  }
  const quote = '이전 판의 설명입니다.';
  await db.prepare('INSERT INTO threads(id,page,revision,anchor,kind,body,author_id,author_name,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)').bind(noteId, 'ch01-ilp.html', 'a'.repeat(64), JSON.stringify({ exact: quote, prefix: '', suffix: '', section: '', start: 0, end: quote.length }), 'comment', '설명을 보완해 주세요.', 'test-reader', '독자', '2026-11-14T00:00:00.000Z', '2026-11-14T00:00:00.000Z').run();
  for (const mobile of [false, true]) {
    const surface = mobile ? 'mobile' : 'desktop', context = await browser.newContext({ viewport: { width: mobile ? 390 : 1440, height: mobile ? 844 : 1000 }, isMobile: mobile, hasTouch: mobile });
    const page = await context.newPage(), errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto(origin + '/course/index.html');
    await page.locator('#architecture-map-title').waitFor({ state: 'attached' });
    await page.getByText('v2 · 최신판', { exact: true }).waitFor();
    assert.equal(await page.locator('.processor-history svg circle').count(), 8);
    await page.evaluate(() => document.fonts.ready);
    const overflow = await page.locator('.processor-history svg').evaluate(svg => [...svg.querySelectorAll('text')].filter(t => {
      const x = Number(t.getAttribute('x')), box = t.getBBox();
      const right = x < 140 ? 135 : x < 390 ? 369 : x < 675 ? 654 : x < 965 ? 939 : 1229;
      return box.x + box.width > right + 1;
    }).map(t => t.textContent));
    assert.deepEqual(overflow, [], 'Timeline labels must fit within their columns.');
    await page.locator('#architecture-history').scrollIntoViewIfNeeded();
    await page.screenshot({ path: 'build/qa/' + surface + '-architecture-history.png', fullPage: false });
    await page.locator('.processor-history-text summary').click();
    await page.getByRole('heading', { name: '1980년대 · VLIW', exact: true }).waitFor();
    await page.screenshot({ path: 'build/qa/' + surface + '-history-text.png' });
    await page.locator('.processor-history-text summary').click();
    await page.evaluate(() => document.documentElement.setAttribute('data-theme', 'dark'));
    await page.screenshot({ path: 'build/qa/' + surface + '-history-dark.png' });
    await page.evaluate(() => document.documentElement.removeAttribute('data-theme'));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    await page.screenshot({ path: 'build/qa/' + surface + '-architecture-map.png' });
    await page.goto(origin + '/course/ch02-machine.html');
    await page.getByText(/기준판 기록 ·/).waitFor();
    await page.goto(origin + '/course/ch01-ilp.html');
    assert.equal(await page.locator('.formal-notes').getAttribute('open'), null);
    assert.equal(await page.getByText('이 절의 주장은 Lean 저장소', { exact: false }).isVisible(), false);
    await page.locator('.formal-notes summary').click();
    assert.equal(await page.getByText('이 절의 주장은 Lean 저장소', { exact: false }).isVisible(), true);
    await page.locator('.formal-notes summary').click();
    await page.getByRole('button', { name: '변경 이력', exact: true }).click();
    await page.locator('.book-history-list li').nth(1).waitFor();
    await page.getByText('도입 설명을 보완했다.', { exact: true }).waitFor();
    assert.equal(await page.getByRole('link', { name: '관련 독자 의견', exact: true }).getAttribute('href'), '/course/ch01-ilp.html?note=' + noteId);
    const previous = page.locator('.book-history-list li').nth(1);
    await previous.getByRole('button', { name: '현재 판과 비교', exact: true }).click();
    await page.locator('.book-history-diff.removed').filter({ hasText: '이전 판의 설명입니다.' }).waitFor();
    await page.locator('.book-history-diff.added').filter({ hasText: '프로그램의 연산 가운데' }).waitFor();
    await page.screenshot({ path: 'build/qa/' + surface + '-history-diff.png' });
    await previous.getByRole('link', { name: '이 판 읽기', exact: true }).click();
    await page.waitForURL('**/editions/' + oldCommit + '/course/ch01-ilp.html');
    await page.getByText('이전 판의 설명입니다.', { exact: true }).waitFor();
    await page.getByText(/게시본 · 읽기 전용/).waitFor();
    await page.getByText('v1 · 이전 판 (최신 v2)', { exact: true }).waitFor();
    assert.equal(await page.locator('.book-collab-toggle').count(), 0, 'Archived editions must not expose editing/comment creation UI.');
    assert.equal(await page.evaluate(() => window.__editionAsset), 'archived', 'Archived pages must load their own navigation/widget assets.');
    await page.screenshot({ path: 'build/qa/' + surface + '-history-archive.png' });
    if (mobile) await page.getByRole('button', { name: '목차 열기', exact: true }).click();
    await page.locator('.sidebar').getByRole('link', { name: /2 기계 모델/ }).click();
    await page.waitForURL('**/editions/' + oldCommit + '/course/ch02-machine.html');
    await page.goto(origin + '/course/ch01-ilp.html?note=' + noteId);
    await page.getByRole('button', { name: '작성 당시 판 보기', exact: true }).click();
    await page.waitForURL('**/editions/' + oldCommit + '/course/ch01-ilp.html');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false);
    assert.deepEqual(errors, []); evidence.push({ surface, chapter_history: true, comparison: true, archived_assets: true, archived_navigation: true, archive_read_only: true, optional_formal_notes: true, eight_period_timeline: true, latest_badge: true, archived_badge: true, errors });
    await context.close();
  }
  const stalePage = await browser.newPage();
  await stalePage.route('**/course/ch02-machine.html', route => route.fulfill({ contentType: 'text/html', body: sourceAssets['/course/ch02-machine.html'].replaceAll(corpus.revision, 'a'.repeat(64)) }));
  await stalePage.goto(origin + '/course/ch02-machine.html');
  await stalePage.getByText('v1 · 이전 판 (최신 v2)', { exact: true }).waitFor();
  assert.equal(await stalePage.getByRole('link', { name: '최신판으로', exact: true }).getAttribute('href'), '/course/ch02-machine.html');
  await stalePage.close();
  assert.equal((await mf.dispatchFetch(origin + '/editions/' + 'c'.repeat(40) + '/course/ch01-ilp.html')).status, 404);
  assert.equal((await mf.dispatchFetch(origin + '/editions/' + oldCommit + '/course/secrets.json')).status, 404);
  await writeFile('build/qa/history.json', JSON.stringify(evidence, null, 2) + '\n');
  console.log('Publication history, text comparison, pinned archive assets/navigation, optional Lean and mobile reading passed.');
} finally { await browser.close(); await mf.dispose(); }
