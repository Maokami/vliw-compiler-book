// Run only in the secret-free candidate job, after the ordinary deterministic checks.
import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { chapters } from '../course/tools/chapters.ts';

const chapter = process.env.CHAPTER;
// Same pages as tools/continuous_ai.py: a numbered chapter listed in course/assets/course.js.
assert.ok(chapters().some(name => chapter === 'course/' + name)
  || (process.env.MODE === 'feedback' && chapter === 'course/index.html'));
const mf = new Miniflare({ modules: true, scriptPath: 'dist/server/index.js', compatibilityDate: '2026-07-01', d1Databases: ['DB'] });
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const evidence: Array<{
  chapter: string | undefined;
  surface: 'mobile' | 'desktop';
  viewport: { width: number; height: number } | null;
  browser_errors: string[];
  no_horizontal_overflow: boolean;
}> = [];
try {
  const db = await mf.getD1Database('DB');
  const journal = JSON.parse(await readFile('drizzle/meta/_journal.json', 'utf8')) as { entries: { tag: string }[] };
  for (const entry of journal.entries) {
    await db.exec((await readFile('drizzle/' + entry.tag + '.sql', 'utf8')).replaceAll('--> statement-breakpoint', '').replaceAll('\n', ' '));
  }
  const origin = String(await mf.ready).replace(/\/$/, '');
  await mkdir('build/continuous-ai/rendering', { recursive: true });
  for (const mobile of [false, true]) {
    const surface = mobile ? 'mobile' : 'desktop';
    const context = await browser.newContext({
      viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 1000 },
      isMobile: mobile,
      hasTouch: mobile,
    });
    const page = await context.newPage();
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    const response = await page.goto(origin + '/' + chapter, { waitUntil: 'networkidle' });
    assert.equal(response?.status(), 200);
    await page.locator('article.content.book').waitFor();
    await page.evaluate(() => document.fonts.ready);
    assert.deepEqual(errors, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await page.screenshot({ path: `build/continuous-ai/rendering/${surface}.png`, fullPage: true });
    evidence.push({ chapter, surface, viewport: page.viewportSize(), browser_errors: errors, no_horizontal_overflow: true });
    await context.close();
  }
  await writeFile('build/continuous-ai/rendering/evidence.json', JSON.stringify(evidence, null, 2) + '\n');
} finally {
  await browser.close();
  await mf.dispose();
}
