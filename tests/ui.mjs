import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { readFile, mkdir, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { chapters, items } from '../course/tools/chapters.mjs';
// Pages under test are looked up in the sidebar list (course/assets/course.js), not by file name.
const walkthrough = items().find(([, label]) => label === 'A')[0];
const sources = await Promise.all(chapters().map(name => readFile('course/' + name, 'utf8')));
const tableChapters = chapters().filter((_, i) => sources[i].includes('data-sample="table9-1"'));
assert.equal(tableChapters.length, 1, 'Exactly one chapter holds the fixed-sample tiles widget.');
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'] });
const db = await mf.getD1Database('DB');
const journal = JSON.parse(await readFile('drizzle/meta/_journal.json', 'utf8'));
for (const entry of journal.entries) await db.exec((await readFile('drizzle/' + entry.tag + '.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
const origin = String(await mf.ready).replace(/\/$/, '');
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const evidence = [];
await mkdir('build/qa', { recursive: true });
try {
  for (const mobile of [false, true]) {
    const name = mobile ? 'mobile' : 'desktop';
    const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 1000 }, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: 1 });
    const page = await context.newPage(), errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/course/ch03-contract.html');
    await page.waitForSelector('.note-marker');
    const marker = page.locator('.note-marker').first();
    const paragraph = page.locator('article > p[data-note-block]').first();
    const toolbar = page.getByRole('toolbar', { name: '선택 문장 작업' });
    if (mobile) {
      assert.equal(await marker.evaluate(node => getComputedStyle(node).pointerEvents), 'none');
      assert.ok((await page.locator('article').boundingBox()).width >= 350, 'Notes must leave room for the mobile reading column.');
      assert.equal(await toolbar.isVisible(), false);
      await paragraph.tap();
      await toolbar.getByRole('button', { name: '메모 남기기', exact: true }).tap();
      assert.equal(await page.locator('.note-compose-quote').textContent(), await paragraph.textContent());
    } else {
      await marker.hover();
      await marker.click();
    }
    await page.getByRole('textbox', { name: '표시할 이름', exact: true }).fill('검증-' + name);
    await page.getByRole('button', { name: '이름 설정', exact: true }).click();
    assert.equal(await page.getByRole('button', { name: /GitHub으로 로그인|GitHub 계정 연결/ }).count(), 0);
    if (await page.getByRole('textbox', { name: '메모', exact: true }).count() === 0) await page.locator('.note-add').getByRole('button', { name: '＋ 메모', exact: true }).click();
    await page.getByRole('textbox', { name: '메모', exact: true }).fill('메모 확인 ' + name);
    await page.locator('.book-collab-body').getByRole('button', { name: '메모 남기기', exact: true }).click();
    await page.getByText('메모 확인 ' + name, { exact: true }).waitFor();
    const thread = page.locator('.book-collab-thread').filter({ hasText: '메모 확인 ' + name });
    await thread.getByRole('button', { name: '수정', exact: true }).click();
    await page.getByRole('textbox', { name: '수정할 내용', exact: true }).fill('수정한 메모 ' + name);
    await page.getByRole('button', { name: '수정 저장', exact: true }).click();
    await page.getByText('수정한 메모 ' + name, { exact: true }).waitFor();
    const edited = page.locator('.book-collab-thread').filter({ hasText: '수정한 메모 ' + name });
    await edited.getByRole('textbox', { name: '답글', exact: true }).fill('답글 확인 ' + name);
    await edited.getByRole('button', { name: '답글 남기기', exact: true }).click();
    await page.getByText('답글 확인 ' + name, { exact: true }).waitFor();
    await page.locator('.book-collab-reply').filter({ hasText: '답글 확인 ' + name }).getByRole('button', { name: '수정', exact: true }).click();
    await page.getByRole('textbox', { name: '수정할 내용', exact: true }).fill('수정한 답글 ' + name);
    await page.getByRole('button', { name: '수정 저장', exact: true }).click();
    await page.getByText('수정한 답글 ' + name, { exact: true }).waitFor();
    await page.locator('.book-collab-reply').filter({ hasText: '수정한 답글 ' + name }).getByRole('button', { name: '삭제', exact: true }).click();
    await page.getByText('수정한 답글 ' + name, { exact: true }).waitFor({ state: 'hidden' });
    await page.screenshot({ path: 'build/qa/' + name + '-notes.png' });
    const panelBox = await page.locator('.book-collab-panel').boundingBox();
    assert.ok(panelBox.x >= 0 && panelBox.x + panelBox.width <= (mobile ? 391 : 1441));
    if (mobile) assert.ok(panelBox.y > 0 && panelBox.y + panelBox.height <= 845);
    await page.getByRole('button', { name: '닫기', exact: true }).click();
    if (mobile) {
      await paragraph.tap();
      await toolbar.getByRole('button', { name: /메모 [1-9]\d*개 보기/ }).tap();
      await page.getByText('수정한 메모 ' + name, { exact: true }).waitFor();
      await page.getByRole('button', { name: '닫기', exact: true }).tap();
    } else {
      await page.locator('.note-marker.has-notes').first().hover();
      await page.locator('.note-preview').waitFor({ state: 'visible' });
      assert.ok((await page.locator('.note-preview').textContent()).includes('수정한 메모'));
      await page.screenshot({ path: 'build/qa/desktop-hover.png' });
    }
    // New reference pages must be reachable through the actual book navigation.
    if (mobile) await page.getByRole('button', { name: '목차 열기', exact: true }).click();
    await page.locator(`.sidebar a[href="${walkthrough}"]`).click();
    await page.locator('#registers').scrollIntoViewIfNeeded();
    assert.match(await page.locator('h1').textContent(), /부록 A/);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await page.screenshot({ path: 'build/qa/' + name + '-walkthrough.png' });
    if (mobile) await page.getByRole('button', { name: '목차 열기', exact: true }).click();
    await page.locator('.sidebar a[href="glossary.html"]').click();
    await page.locator('#g-reg').scrollIntoViewIfNeeded();
    assert.equal(await page.locator('h1').textContent(), '용어집');
    if (mobile) assert.ok((await page.locator('#g-reg + .tbl-wrap .glossary td').nth(1).boundingBox()).width >= 240, 'Mobile definitions must read as full-width cards.');
    await page.screenshot({ path: 'build/qa/' + name + '-glossary.png' });
    assert.equal(await page.getByRole('button', { name: /AI에 질문|질문 꾸러미/ }).count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    // The textbook table and widget must use the same concrete input.
    await page.goto(origin + '/course/' + tableChapters[0]);
    const tiles = page.locator('[data-widget="tiles"]').nth(1);
    await tiles.getByText('완료 시간', {exact:false}).first().waitFor();
    assert.match(await tiles.locator('.w-stats').textContent(), /완료 시간 64 cycle/);
    const sample = tiles.getByRole('combobox', {name:'지연 표본', exact:true});
    await sample.selectOption('generated');
    assert.match(await tiles.locator('.w-stats').textContent(), /완료 시간 58 cycle/);
    await sample.selectOption('table9-1');
    await tiles.getByRole('spinbutton', {name:'버퍼 수', exact:true}).fill('1');
    await tiles.getByRole('spinbutton', {name:'버퍼 수', exact:true}).dispatchEvent('change');
    assert.match(await tiles.locator('.w-stats').textContent(), /완료 시간 92 cycle/);
    assert.deepEqual(errors, []);
    evidence.push({ surface: name, viewport: mobile ? '390x844 touch emulation' : '1440x1000', add: true, edit: true, reply: true, reply_edit: true, reply_delete: true, hover: !mobile, appendix_navigation: true, glossary_navigation: true, no_horizontal_overflow: true, browser_errors: errors });
    await context.close();
  }
  await writeFile('build/qa/ui.json', JSON.stringify(evidence, null, 2)); console.log(JSON.stringify(evidence, null, 2));
} finally { await browser.close(); await mf.dispose(); }
