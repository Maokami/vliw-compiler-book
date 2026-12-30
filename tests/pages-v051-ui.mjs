import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { chromium } from 'playwright';

const PAGES_DIR = path.resolve('build/pages');
const ALL_PAGES = [
  'index.html',
  'ch01-ilp.html', 'ch02-machine.html', 'ch03-contract.html', 'ch04-deps.html',
  'ch05-list.html', 'ch06-modulo.html', 'ch07-registers.html', 'ch08-regions.html',
  'ch09-loops.html', 'ch10-clusters.html', 'ch11-isa.html', 'ch12-tiles.html',
  'ch13-async.html', 'ch14-trust.html', 'ch15-sota.html',
  'apA-walkthrough.html', 'apB-hexagon.html',
  'cheatsheet.html', 'glossary.html', 'references.html', 'reader-guide.html',
];
const CHAPTERS = ALL_PAGES.filter(p => /^(?:ch\d\d|ap[A-Z])-/.test(p));

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
};

execFileSync('python3', ['tools/build_pages.py'], { stdio: 'inherit' });
await mkdir('build/qa', { recursive: true });

const server = http.createServer(async (req, res) => {
  const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
  const full = path.join(PAGES_DIR, urlPath === '/' ? 'index.html' : urlPath);
  try {
    const body = await readFile(full);
    res.writeHead(200, { 'content-type': MIME[path.extname(full)] || 'application/octet-stream' });
    res.end(body);
  } catch {
    res.writeHead(404);
    res.end('Not Found');
  }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const { port } = server.address();
const base = `http://127.0.0.1:${port}/course`;

const browser = await chromium.launch({ headless: true, ...(process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {}) });
const report = { viewports: {}, widgets: {}, errors: [] };

try {
  for (const vp of [
    { name: 'mobile-390x844', width: 390, height: 844, isMobile: true, hasTouch: true },
    { name: 'desktop-1280x900', width: 1280, height: 900, isMobile: false, hasTouch: false },
  ]) {
    const context = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      isMobile: vp.isMobile,
      hasTouch: vp.hasTouch,
    });
    const page = await context.newPage();
    const pageErrors = [];
    page.on('pageerror', err => pageErrors.push(err.message));

    const results = [];
    for (const name of ALL_PAGES) {
      await page.goto(`${base}/${name}`, { waitUntil: 'load' });
      const metrics = await page.evaluate((pageName) => {
        const doc = document.documentElement;
        const overflow = doc.scrollWidth - doc.clientWidth;
        const header = document.querySelector('header.book-header');
        const headerBox = header ? header.getBoundingClientRect() : null;
        const headerTitle = header ? header.querySelector('.book-header-title') : null;
        const headerTitleStyle = headerTitle ? getComputedStyle(headerTitle) : null;

        const guide = document.querySelector('aside.chapter-guide');
        const guideLabels = guide
          ? [...guide.querySelectorAll('p > strong:first-child')].map(el => el.textContent.trim())
          : [];

        const mathDefs = document.querySelectorAll('.def.math-block.math-block--definition');
        const mathThms = document.querySelectorAll('.prop.math-block.math-block--theorem');
        const mathExs = document.querySelectorAll('.example.math-block.math-block--example');
        const doubleBorderMath = [...document.querySelectorAll('.math-block')].filter(el => {
          const s = getComputedStyle(el);
          return s.borderTopWidth !== '0px' || s.borderRightWidth !== '0px' || s.borderBottomWidth !== '0px';
        }).length;

        const bodyTables = [...document.querySelectorAll('article table')].filter(
          t => !t.closest('.widget, [data-widget], [data-reservation-demo], .reader-tools, .study')
        );
        const wrappedBodyTables = bodyTables.filter(t => t.classList.contains('tabular') && t.closest('.table-scroll')).length;
        const firstColKeepAll = bodyTables.every(t => {
          const cells = [...t.querySelectorAll('thead th:first-child, tbody td:first-child')];
          return cells.every(cell => getComputedStyle(cell).wordBreak === 'keep-all');
        });

        const widgetTables = [...document.querySelectorAll('.widget table, [data-widget] table, [data-reservation-demo] table')];
        const pollutedWidgetTables = widgetTables.filter(t => t.classList.contains('tabular') || t.closest('.table-scroll')).length;

        const exDrawer = document.querySelector('details.chapter-appendix[data-kind="exercises"]');
        const solDrawer = document.querySelector('details.chapter-appendix[data-kind="solutions"]');
        const notesDrawer = document.querySelector('details.chapter-appendix[data-kind="notes"]');
        const refsDrawer = document.querySelector('details.chapter-appendix[data-kind="references"]');
        const formalDrawer = document.querySelector('details.chapter-appendix[data-kind="formal"]');
        const exInlineAnswers = [...document.querySelectorAll('details.chapter-appendix[data-kind="exercises"] details.reading-detail')];
        const anyInlineOpen = exInlineAnswers.some(d => d.open);

        const study = document.querySelector('aside.reader-tools.study#reader-tools');
        const studyStyle = study ? getComputedStyle(study) : null;

        const missingWidgets = document.querySelectorAll('.widget-missing').length;
        const mountedWidgets = document.querySelectorAll('.widget[data-mounted="1"]').length;

        return {
          page: pageName,
          scrollWidth: doc.scrollWidth,
          clientWidth: doc.clientWidth,
          overflow,
          headerHeight: headerBox ? Math.round(headerBox.height) : null,
          headerSingleRow: headerBox ? headerBox.height <= 64 : null,
          headerTitleEllipsis: headerTitleStyle ? (headerTitleStyle.whiteSpace === 'nowrap' && headerTitleStyle.textOverflow === 'ellipsis') : null,
          hasGuide: Boolean(guide),
          guideLabels,
          mathCounts: { def: mathDefs.length, thm: mathThms.length, ex: mathExs.length },
          doubleBorderMath,
          bodyTables: bodyTables.length,
          wrappedBodyTables,
          firstColKeepAll,
          widgetTables: widgetTables.length,
          pollutedWidgetTables,
          exOpen: exDrawer ? exDrawer.open : null,
          solOpen: solDrawer ? solDrawer.open : null,
          notesOpen: notesDrawer ? notesDrawer.open : null,
          refsOpen: refsDrawer ? refsDrawer.open : null,
          formalOpen: formalDrawer ? formalDrawer.open : null,
          exInlineCount: exInlineAnswers.length,
          anyInlineOpen,
          hasStudy: Boolean(study),
          studyMarginTop: studyStyle ? parseFloat(studyStyle.marginTop) : null,
          missingWidgets,
          mountedWidgets,
        };
      }, name);

      results.push(metrics);

      assert.ok(metrics.overflow <= 0, `${vp.name} ${name}: horizontal overflow ${metrics.overflow}px (scrollWidth=${metrics.scrollWidth}, clientWidth=${metrics.clientWidth})`);
      assert.equal(metrics.missingWidgets, 0, `${vp.name} ${name}: missing widget`);
      assert.equal(metrics.pollutedWidgetTables, 0, `${vp.name} ${name}: widget table wrapped/tabular`);
      assert.equal(metrics.wrappedBodyTables, metrics.bodyTables, `${vp.name} ${name}: unwrapped body tables`);
      assert.equal(metrics.firstColKeepAll, true, `${vp.name} ${name}: table first column keep-all failed`);
      assert.equal(metrics.doubleBorderMath, 0, `${vp.name} ${name}: double border on math-block`);

      if (name !== 'reader-guide.html') {
        assert.equal(metrics.headerSingleRow, true, `${vp.name} ${name}: header height=${metrics.headerHeight}`);
        assert.equal(metrics.headerTitleEllipsis, true, `${vp.name} ${name}: header title ellipsis`);
      }

      if (CHAPTERS.includes(name)) {
        assert.equal(metrics.hasGuide, true, `${vp.name} ${name}: missing chapter-guide`);
        assert.deepEqual(metrics.guideLabels, ['이 장에서.', '선수 지식.', '이어지는 내용.'], `${vp.name} ${name}: bad guide labels`);
        assert.equal(metrics.hasStudy, true, `${vp.name} ${name}: missing .study card`);
        assert.ok(metrics.studyMarginTop >= 36, `${vp.name} ${name}: .study marginTop=${metrics.studyMarginTop}`);
        if (name !== 'apB-hexagon.html') {
          assert.equal(metrics.exOpen, true, `${vp.name} ${name}: exercises not open by default`);
          assert.equal(metrics.anyInlineOpen, false, `${vp.name} ${name}: inline exercise answer open by default`);
        }
        if (name.startsWith('ch')) {
          assert.equal(metrics.solOpen, false, `${vp.name} ${name}: solutions open by default`);
          assert.equal(metrics.notesOpen, false, `${vp.name} ${name}: notes open by default`);
          assert.equal(metrics.refsOpen, false, `${vp.name} ${name}: references open by default`);
          assert.equal(metrics.formalOpen, false, `${vp.name} ${name}: formal-notes open by default`);
        }
      }
    }

    // Capture reference screenshots of key pages
    for (const sample of ['index.html', 'ch01-ilp.html', 'ch06-modulo.html', 'apA-walkthrough.html']) {
      await page.goto(`${base}/${sample}`, { waitUntil: 'load' });
      await page.screenshot({ path: `build/qa/v051-${vp.name}-${sample.replace('.html', '')}.png` });
    }

    // Interactive checks on this viewport
    // 1. ch01 axpy widget interaction + #solutions auto-open + #choose-passage UI
    await page.goto(`${base}/ch01-ilp.html`, { waitUntil: 'load' });
    const axpy = page.locator('[data-widget="axpy"]').first();
    await axpy.locator('.w-stats').waitFor();
    const axpyBefore = await axpy.locator('.w-stats').textContent();
    assert.match(axpyBefore, /14/);
    await axpy.locator('select').first().selectOption('serial');
    const axpyAfter = await axpy.locator('.w-stats').textContent();
    assert.match(axpyAfter, /56/);

    // Verify #solutions drawer opens on first jump, re-opens on same-hash jump from .reader-jumps AND .local-toc
    const solDrawer = page.locator('details.chapter-appendix[data-kind="solutions"]');
    assert.equal(await solDrawer.evaluate(el => el.open), false);
    await page.locator('.reader-jumps a[href="#solutions"]').click();
    assert.equal(await solDrawer.evaluate(el => el.open), true);
    await solDrawer.locator(':scope > summary').click();
    assert.equal(await solDrawer.evaluate(el => el.open), false);
    // Same-hash re-selection from top .reader-jumps
    await page.locator('.reader-jumps a[href="#solutions"]').click();
    assert.equal(await solDrawer.evaluate(el => el.open), true);
    // Close again, then same-hash re-selection from sidebar .local-toc
    await solDrawer.locator(':scope > summary').click();
    assert.equal(await solDrawer.evaluate(el => el.open), false);
    if (vp.isMobile) await page.locator('header.book-header .menu-btn').click();
    await page.locator('.sidebar .local-toc a[href="#solutions"]').click();
    assert.equal(await solDrawer.evaluate(el => el.open), true);

    // Verify P2 #1: jumping to a body section (#serial-vs-overlap) and a [data-passage] anchor clears sticky header
    if (vp.isMobile) await page.locator('header.book-header .menu-btn').click();
    await page.locator('.sidebar .local-toc a[href="#serial-vs-overlap"]').click();
    await page.waitForTimeout(100);
    const secClear = await page.evaluate(() => {
      const hdr = document.querySelector('header.book-header').getBoundingClientRect();
      const target = document.getElementById('serial-vs-overlap').getBoundingClientRect();
      return { headerBottom: Math.round(hdr.bottom), targetTop: Math.round(target.top) };
    });
    assert.ok(
      secClear.targetTop >= secClear.headerBottom,
      `${vp.name}: #serial-vs-overlap top (${secClear.targetTop}) obscured by header bottom (${secClear.headerBottom})`
    );
    const passageClear = await page.evaluate(() => {
      const p = document.querySelector('article p[id][data-passage="serial-vs-overlap"]');
      if (!p) return null;
      location.hash = '#' + p.id;
      p.scrollIntoView();
      const hdr = document.querySelector('header.book-header').getBoundingClientRect();
      const rect = p.getBoundingClientRect();
      return { headerBottom: Math.round(hdr.bottom), targetTop: Math.round(rect.top) };
    });
    assert.ok(
      passageClear && passageClear.targetTop >= passageClear.headerBottom,
      `${vp.name}: [data-passage] top (${passageClear?.targetTop}) obscured by header bottom (${passageClear?.headerBottom})`
    );

    // Verify P2 #2: beforeprint expands closed chapter-appendix drawers; afterprint restores only print-opened ones
    await solDrawer.locator(':scope > summary').click();
    assert.equal(await solDrawer.evaluate(el => el.open), false);
    const notesDrawer = page.locator('details.chapter-appendix[data-kind="notes"]');
    await notesDrawer.locator(':scope > summary').click();
    assert.equal(await notesDrawer.evaluate(el => el.open), true);
    const printState = await page.evaluate(() => {
      const stateOf = () => Object.fromEntries(
        [...document.querySelectorAll('details.chapter-appendix')].map(d => [d.dataset.kind, d.open])
      );
      const before = stateOf();
      window.dispatchEvent(new Event('beforeprint'));
      const during = stateOf();
      window.dispatchEvent(new Event('afterprint'));
      const after = stateOf();
      return { before, during, after };
    });
    assert.deepEqual(printState.before, { notes: true, references: false, exercises: true, solutions: false, formal: false });
    assert.deepEqual(printState.during, { notes: true, references: true, exercises: true, solutions: true, formal: true });
    assert.deepEqual(printState.after, { notes: true, references: false, exercises: true, solutions: false, formal: false });
    await notesDrawer.locator(':scope > summary').click();

    // Verify inline exercise answer opens on click
    const firstAns = page.locator('details.chapter-appendix[data-kind="exercises"] details.reading-detail').first();
    assert.equal(await firstAns.evaluate(el => el.open), false);
    await firstAns.locator('summary').click();
    assert.equal(await firstAns.evaluate(el => el.open), true);

    // Verify WCAG contrast >= 4.5:1 for Tier 2 exercise answer summary & body in light, system dark, and manual dark
    const measureContrast = async (selector) => page.evaluate((sel) => {
      const parseRgba = (str) => {
        const m = str && str.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)/i);
        if (!m) return [0, 0, 0, 0];
        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
      };
      const blend = (top, bottom) => {
        const a = top[3];
        return [
          top[0] * a + bottom[0] * (1 - a),
          top[1] * a + bottom[1] * (1 - a),
          top[2] * a + bottom[2] * (1 - a),
          1,
        ];
      };
      const lum = ([r, g, b]) => {
        const c = [r, g, b].map(v => {
          const s = v / 255;
          return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
        });
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
      };
      const el = document.querySelector(sel);
      if (!el) return null;
      const chain = [];
      for (let node = el; node; node = node.parentElement) {
        const bg = parseRgba(getComputedStyle(node).backgroundColor);
        if (bg[3] > 0) chain.push(bg);
      }
      let bg = [255, 255, 255, 1];
      for (let i = chain.length - 1; i >= 0; i--) bg = blend(chain[i], bg);
      const fg = blend(parseRgba(getComputedStyle(el).color), bg);
      const l1 = lum(fg), l2 = lum(bg);
      return Number(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)).toFixed(2));
    }, selector);

    const contrastResults = {};
    const closedSummarySel = 'details.chapter-appendix[data-kind="exercises"] details.reading-detail:not([open]) > summary';
    const openParaSel = 'details.chapter-appendix[data-kind="exercises"] details.reading-detail[open] > p';
    for (const mode of [
      { key: 'light', scheme: 'light', attr: null },
      { key: 'systemDark', scheme: 'dark', attr: null },
      { key: 'manualDark', scheme: 'light', attr: 'dark' },
    ]) {
      await page.emulateMedia({ colorScheme: mode.scheme });
      await page.evaluate((attr) => {
        if (attr) document.documentElement.setAttribute('data-theme', attr);
        else document.documentElement.removeAttribute('data-theme');
      }, mode.attr);
      const closedRatio = await measureContrast(closedSummarySel);
      const openParaRatio = await measureContrast(openParaSel);
      assert.ok(closedRatio >= 4.5, `${vp.name} ${mode.key}: closed answer summary contrast ${closedRatio} < 4.5`);
      assert.ok(openParaRatio >= 4.5, `${vp.name} ${mode.key}: open answer paragraph contrast ${openParaRatio} < 4.5`);
      let hoverRatio = null;
      if (!vp.isMobile) {
        await page.locator(closedSummarySel).first().hover();
        await page.waitForTimeout(200);
        hoverRatio = await measureContrast(closedSummarySel);
        assert.ok(hoverRatio >= 4.5, `${vp.name} ${mode.key}: hovered answer summary contrast ${hoverRatio} < 4.5`);
        await page.mouse.move(0, 0);
        await page.waitForTimeout(200);
      }
      contrastResults[mode.key] = { closedSummary: closedRatio, hoverSummary: hoverRatio, openParagraph: openParaRatio };
    }
    await page.emulateMedia({ colorScheme: 'light' });
    await page.evaluate(() => document.documentElement.removeAttribute('data-theme'));

    // Verify legacy localStorage vliw-theme='dark' on light OS migrates cleanly to 'dark' instead of 'system'
    await page.evaluate(() => {
      localStorage.removeItem('vliw-reader:theme');
      localStorage.setItem('vliw-theme', 'dark');
    });
    await page.reload({ waitUntil: 'load' });
    const migratedTheme = await page.evaluate(() => ({
      vnext: localStorage.getItem('vliw-reader:theme'),
      legacy: localStorage.getItem('vliw-theme'),
      dataTheme: document.documentElement.getAttribute('data-theme'),
      textbookDark: document.documentElement.hasAttribute('data-textbook-dark'),
      label: document.querySelector('.reader-theme')?.textContent?.trim() || '',
    }));
    assert.deepEqual(migratedTheme, {
      vnext: '"dark"',
      legacy: 'dark',
      dataTheme: 'dark',
      textbookDark: true,
      label: '테마 · 다크',
    });
    await page.evaluate(() => {
      localStorage.removeItem('vliw-reader:theme');
      localStorage.removeItem('vliw-theme');
      document.documentElement.removeAttribute('data-theme');
      document.documentElement.removeAttribute('data-textbook-dark');
    });
    await page.reload({ waitUntil: 'load' });

    // Verify #choose-passage and #saved-passages inside Tier 4 .study card
    await page.locator('#choose-passage').click();
    await page.locator('[data-passage]').first().click();
    await page.locator('.passage-actions').getByRole('button', { name: '문단 저장' }).click();
    await page.locator('#saved-passages summary').click();
    assert.ok((await page.locator('#saved-passage-list li').count()) >= 1);

    // Verify menu-btn toggle round-trip + TOC navigation on BOTH mobile 390px and desktop 1280px
    const menuBtn = page.locator('header.book-header .menu-btn');
    const sidebar = page.locator('aside.sidebar');
    const headerBox = await page.locator('header.book-header').boundingBox();
    const btnBox = await menuBtn.boundingBox();
    assert.ok(btnBox && btnBox.width > 0 && btnBox.height > 0, `${vp.name}: menu-btn must be visible`);
    if (vp.isMobile) {
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'false');
      const closedSidebarBox = await sidebar.boundingBox();
      assert.ok(closedSidebarBox.x + closedSidebarBox.width <= 1, 'mobile sidebar should start off-screen');
      await menuBtn.click();
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'true');
      await page.waitForTimeout(250);
      const openSidebarBox = await sidebar.boundingBox();
      assert.ok(openSidebarBox.x >= -1 && openSidebarBox.width >= 200, 'mobile sidebar should slide into view');
      assert.ok(openSidebarBox.y >= headerBox.height - 1, `mobile sidebar y=${openSidebarBox.y} must sit below header h=${headerBox.height}`);
      const hitMenuBtn = await page.evaluate(() => {
        const btn = document.querySelector('header.book-header .menu-btn');
        const r = btn.getBoundingClientRect();
        const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return top === btn || btn.contains(top);
      });
      assert.equal(hitMenuBtn, true, 'mobile menu-btn must remain clickable above open sidebar');
      await menuBtn.click();
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'false');
      await page.waitForTimeout(250);
      const restoredBox = await sidebar.boundingBox();
      assert.ok(restoredBox.x + restoredBox.width <= 1, 'mobile sidebar should close via same menu-btn');
      // Open again and navigate via TOC link
      await menuBtn.click();
      await page.waitForTimeout(250);
      await sidebar.locator('a[href="ch02-machine.html"]').click();
      await page.waitForURL('**/ch02-machine.html');
    } else {
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'true');
      const openSidebarBox = await sidebar.boundingBox();
      assert.ok(openSidebarBox && openSidebarBox.width >= 240, 'desktop sidebar should start expanded');
      assert.ok(openSidebarBox.y >= headerBox.height - 1, 'desktop sidebar should sit below header');
      await menuBtn.click();
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'false');
      assert.equal(await sidebar.boundingBox(), null, 'desktop sidebar should collapse on menu-btn click');
      await menuBtn.click();
      assert.equal(await menuBtn.getAttribute('aria-expanded'), 'true');
      const restoredBox = await sidebar.boundingBox();
      assert.ok(restoredBox && restoredBox.width >= 240, 'desktop sidebar should restore on second menu-btn click');
      await sidebar.locator('a[href="ch02-machine.html"]').click();
      await page.waitForURL('**/ch02-machine.html');
    }

    // 2. ch05 greedy scheduler widget interaction
    await page.goto(`${base}/ch05-list.html`, { waitUntil: 'load' });
    const greedy = page.locator('[data-widget="greedy"]').first();
    await greedy.waitFor();
    await greedy.getByRole('button', { name: '한 cycle 진행' }).click();
    await greedy.getByRole('tab', { name: '완전 탐색' }).click();
    await greedy.getByText(/최적|7/, { exact: false }).first().waitFor();

    // 3. ch06 modulo scheduler widget interaction
    await page.goto(`${base}/ch06-modulo.html`, { waitUntil: 'load' });
    const modulo = page.locator('[data-widget="modulo"]').first();
    await modulo.locator('.w-stats').waitFor();
    const modBefore = await modulo.locator('.w-stats').textContent();
    assert.match(modBefore, /II\s+2/);
    await modulo.locator('select').first().selectOption('axpy');
    const modAxpy = await modulo.locator('.w-stats').textContent();
    assert.match(modAxpy, /II\s+1/);
    await modulo.locator('select').first().selectOption('axpy-mul3');
    const modMul3 = await modulo.locator('.w-stats').textContent();
    assert.match(modMul3, /II\s+3/);

    // 4. ch02 reservation-demo widget
    await page.goto(`${base}/ch02-machine.html`, { waitUntil: 'load' });
    const resDemo = page.locator('[data-reservation-demo]').first();
    await resDemo.waitFor();
    assert.ok((await resDemo.textContent()).length > 20);

    // 5. ch13 tiles + blockflag + queues widgets
    await page.goto(`${base}/ch13-async.html`, { waitUntil: 'load' });
    assert.equal(await page.locator('.widget[data-mounted="1"]').count(), 4);
    const queues = page.locator('[data-widget="queues"]').first();
    await queues.getByRole('button', { name: '끝까지' }).click();
    await queues.getByText(/교착|deadlock/i).first().waitFor();

    // 6. On desktop, verify @container main on .layout renders 2-column grid with .context-lane in right rail
    if (!vp.isMobile) {
      await page.locator('header.book-header .menu-btn').click(); // nav-collapsed at 1280x900
      const collapsedGrid = await page.evaluate(() => {
        const m = document.querySelector('main');
        const art = document.querySelector('main > article.content.book');
        const lane = document.querySelector('main > .context-lane');
        return {
          mainDisplay: getComputedStyle(m).display,
          laneDisplay: getComputedStyle(lane).display,
          artRight: Math.round(art.getBoundingClientRect().right),
          laneLeft: Math.round(lane.getBoundingClientRect().left),
        };
      });
      assert.equal(collapsedGrid.mainDisplay, 'grid', 'desktop collapsed sidebar: main must be display:grid');
      assert.equal(collapsedGrid.laneDisplay, 'flex', 'desktop collapsed sidebar: .context-lane must be visible');
      assert.ok(collapsedGrid.laneLeft >= collapsedGrid.artRight - 1, `context-lane (${collapsedGrid.laneLeft}) must sit right of article (${collapsedGrid.artRight})`);
      await page.locator('header.book-header .menu-btn').click(); // restore sidebar

      await page.setViewportSize({ width: 1440, height: 900 });
      const wideGrid = await page.evaluate(() => {
        const m = document.querySelector('main');
        const art = document.querySelector('main > article.content.book');
        const lane = document.querySelector('main > .context-lane');
        return {
          mainDisplay: getComputedStyle(m).display,
          laneDisplay: getComputedStyle(lane).display,
          artRight: Math.round(art.getBoundingClientRect().right),
          laneLeft: Math.round(lane.getBoundingClientRect().left),
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        };
      });
      assert.equal(wideGrid.mainDisplay, 'grid', '1440px open sidebar: main must be display:grid');
      assert.equal(wideGrid.laneDisplay, 'flex', '1440px open sidebar: .context-lane must be visible');
      assert.ok(wideGrid.laneLeft >= wideGrid.artRight - 1, `1440px context-lane (${wideGrid.laneLeft}) must sit right of article (${wideGrid.artRight})`);
      assert.ok(wideGrid.overflow <= 0, `1440px overflow=${wideGrid.overflow}`);
      await page.setViewportSize({ width: vp.width, height: vp.height });
    }

    assert.deepEqual(pageErrors, [], `${vp.name}: page errors: ${pageErrors.join('; ')}`);

    report.viewports[vp.name] = {
      pagesChecked: results.length,
      overflowCount: results.filter(r => r.overflow > 0).length,
      maxOverflowPx: Math.max(...results.map(r => r.overflow)),
      chaptersWithGuide: results.filter(r => r.hasGuide).length,
      totalBodyTables: results.reduce((s, r) => s + r.bodyTables, 0),
      wrappedBodyTables: results.reduce((s, r) => s + r.wrappedBodyTables, 0),
      widgetTablesChecked: results.reduce((s, r) => s + r.widgetTables, 0),
      pollutedWidgetTables: results.reduce((s, r) => s + r.pollutedWidgetTables, 0),
      pageErrors: pageErrors.length,
    };
    report.widgets[vp.name] = {
      axpySerialSwitch: true,
      greedyExactTab: true,
      moduloKernelSwitch: true,
      reservationDemoMounted: true,
      queuesDeadlockRun: true,
      solutionsAutoOpen: true,
      solutionsSameHashReopen: true,
      anchorScrollClearsHeader: true,
      printDrawerRestore: true,
      menuBtnToggleRoundTrip: true,
      contrast: contrastResults,
      studyPassageSave: true,
    };
    await context.close();
  }
  await writeFile('build/qa/v051-pages-report.json', JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser.close();
  server.close();
}
