import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { mkdir, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';

const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'] });
const db = await mf.getD1Database('DB');
await applyLocalMigrations(db);
const origin = String(await mf.ready).replace(/\/$/, '');
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const evidence = [];
try {
  await mkdir('build/qa', { recursive: true });
  for (const mobile of [false, true]) {
    const surface = mobile ? 'mobile' : 'desktop';
    const context = await browser.newContext({ viewport: { width: mobile ? 390 : 1440, height: mobile ? 844 : 1000 }, isMobile: mobile, hasTouch: mobile });
    const page = await context.newPage(), errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/course/ch03-contract.html');
    const paragraph = page.locator('article > p[data-note-block]').first();
    const toolbar = page.getByRole('toolbar', { name: '선택 문장 작업' });
    if (mobile) {
      await paragraph.tap();
      await toolbar.getByRole('button', { name: '수정 제안', exact: true }).tap();
    } else await page.locator('.note-marker').first().click();
    await page.getByRole('textbox', { name: '표시할 이름', exact: true }).fill('제안 검증 ' + surface);
    await page.getByRole('button', { name: '이름 설정', exact: true }).click();
    await page.getByRole('button', { name: '이름 변경', exact: true }).waitFor();
    if (!mobile) {
      if (await page.getByRole('textbox', { name: '메모', exact: true }).count()) await page.getByRole('button', { name: '‹ 메모로 돌아가기', exact: true }).click();
      await page.locator('.note-add').getByRole('button', { name: '수정 제안', exact: true }).click();
    }
    const replacement = '제안한 대체 문장 ' + surface, reason = '읽기 쉬운 설명으로 수정 ' + surface;
    // Use the natural keyboard path, not a selector that hides a wrong focus.
    await page.keyboard.insertText(replacement);
    await page.getByRole('textbox', { name: '수정 이유', exact: true }).fill(reason);
    await page.getByRole('button', { name: '제안 남기기', exact: true }).click();
    await page.getByText(reason, { exact: true }).waitFor();
    const row = await db.prepare("SELECT * FROM threads WHERE kind='proposal' AND body=?").bind(reason).first();
    assert.equal(row.replacement, replacement, 'Opening a proposal must direct typing to its replacement.');
    assert.notEqual(row.replacement, JSON.parse(row.anchor).exact);
    assert.equal(await page.locator('.book-collab-replacement').filter({ hasText: replacement }).count(), 1);
    await page.reload();
    await page.getByRole('button', { name: /^메모 · 제안(?: \d+)?$/ }).click();
    const thread = page.locator('[data-thread="' + row.id + '"]');
    await thread.getByRole('button', { name: '수정', exact: true }).click();
    const edited = '다시 고친 대체 문장 ' + surface;
    await page.keyboard.insertText(edited);
    await page.getByRole('textbox', { name: '수정 이유', exact: true }).fill(reason + ' 2');
    await page.getByRole('button', { name: '수정 저장', exact: true }).click();
    await page.getByText(edited, { exact: true }).waitFor();
    const exported = await (await context.request.get(origin + '/api/proposals/export')).json();
    assert.equal(exported.proposals.find(p => p.id === row.id).replacement, edited);
    assert.equal(exported.proposals.find(p => p.id === row.id).body, reason + ' 2');
    await page.getByRole('button', { name: '닫기', exact: true }).click();
    if (mobile) {
      const selected = await paragraph.evaluate(node => {
        const range = document.createRange();
        range.setStart(node.firstChild, 0);
        range.setEnd(node.firstChild, 12);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        return range.toString();
      });
      await toolbar.getByRole('button', { name: '수정 제안', exact: true }).tap();
      assert.equal(await page.getByRole('textbox', { name: '제안하는 문장', exact: true }).inputValue(), selected);
    } else {
      await page.locator('.note-marker').first().click();
      await page.locator('.note-add').getByRole('button', { name: '수정 제안', exact: true }).click();
    }
    await page.getByRole('textbox', { name: '수정 이유', exact: true }).fill('문장을 바꾸지 않은 제출');
    let sent = 0;
    const count = request => { if (request.method() === 'POST' && request.url().endsWith('/api/threads')) sent++; };
    page.on('request', count);
    await page.getByRole('button', { name: '제안 남기기', exact: true }).click();
    await page.getByRole('status').getByText('제안하는 문장을 원문과 다르게 수정해 주세요.', { exact: true }).waitFor();
    assert.equal(sent, 0, 'Unchanged original text must not be silently submitted as a proposal.');
    assert.deepEqual(errors, []);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.screenshot({ path: 'build/qa/proposal-' + surface + '.png' });
    evidence.push({ surface, typed_replacement_persisted: true, edit_persisted_in_export: true, no_op_rejected: true, browser_errors: errors });
    await context.close();
  }
  await writeFile('build/qa/proposals.json', JSON.stringify(evidence, null, 2) + '\n');
  console.log('Proposal keyboard, edit and export flow passed: desktop + mobile.');
} finally { await browser.close(); await mf.dispose(); }
