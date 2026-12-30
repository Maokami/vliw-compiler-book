// Executed as a module file: inline Node flags interfere with the worker runtime.
import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import assert from 'node:assert/strict';

interface RenderingEvidence {
  chapter: string;
  surface: 'mobile' | 'desktop';
  browser_errors: string[];
  no_horizontal_overflow: boolean;
}

const rawPages = await new Promise<string>(resolve => {
  let s = '';
  process.stdin.on('data', x => { s += String(x); });
  process.stdin.on('end', () => resolve(s));
});
const pages = JSON.parse(rawPages) as string[];
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'] });
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const evidence: RenderingEvidence[] = [];
try {
  const db = await mf.getD1Database('DB');
  const journal = JSON.parse(await readFile('drizzle/meta/_journal.json', 'utf8')) as { entries: { tag: string }[] };
  for (const entry of journal.entries) {
    await db.exec((await readFile('drizzle/' + entry.tag + '.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
  }
  const origin = String(await mf.ready).replace(/\/$/, '');
  await mkdir('build/cloud-artifact/rendering', { recursive: true });
  for (const mobile of [false, true]) {
    const surface = mobile ? 'mobile' : 'desktop';
    const context = await browser.newContext({
      viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 1000 },
      isMobile: mobile,
      hasTouch: mobile,
    });
    for (const chapter of pages) {
      const page = await context.newPage();
      const errors: string[] = [];
      page.on('pageerror', e => errors.push(e.message));
      const response = await page.goto(origin + '/' + chapter, { waitUntil: 'networkidle' });
      assert.equal(response?.status(), 200);
      await page.locator('article').waitFor();
      await page.evaluate(() => document.fonts.ready);
      assert.deepEqual(errors, []);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
      const name = (chapter.split('/').pop() || chapter).replace('.html', '');
      await page.screenshot({ path: `build/cloud-artifact/rendering/${name}-${surface}.png`, fullPage: true });
      evidence.push({ chapter, surface, browser_errors: errors, no_horizontal_overflow: true });
      await page.close();
    }
    await context.close();
  }
  await writeFile('build/cloud-artifact/rendering/evidence.json', JSON.stringify(evidence, null, 2) + '\n');
} finally {
  await browser.close();
  await mf.dispose();
}
