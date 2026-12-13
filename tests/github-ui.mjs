import { chromium } from 'playwright';
import { Miniflare } from 'miniflare';
import { mkdir, writeFile } from 'node:fs/promises';
import assert from 'node:assert/strict';
import { makeHandler } from '../app/worker.js';
const githubOrigin = 'https://archive.example';
import { applyLocalMigrations } from '../tools/local_migrations.mjs';

// Every browser request is intercepted. The production URL is only a local
// origin alias so that the real fixed-origin OAuth checks remain enabled.
// Neither GitHub nor the public textbook receives any request from this test.
const mf = new Miniflare({ modules: true, script: 'export default {fetch(){return new Response("ok")}}', d1Databases: ['DB'] });
const db = await mf.getD1Database('DB');
await applyLocalMigrations(db);
const browser = await chromium.launch({ headless: true, ...(process.env.CI ? {} : { channel: 'chrome' }) });
const evidence = [];
try {
  await mkdir('build/qa', { recursive: true });
  for (const mobile of [false, true]) {
    const surface = mobile ? 'mobile' : 'desktop', width = mobile ? 390 : 1440;
    const profile = { id: mobile ? 7302 : 7301, login: 'book-test-' + surface, type: 'User' };
    const handler = makeHandler({ githubFetch: async input => {
      if (String(input) === 'https://github.com/login/oauth/access_token') return Response.json({ access_token: 'local-test-only', token_type: 'bearer', scope: '' });
      assert.equal(String(input), 'https://api.github.com/user');
      return Response.json(profile);
    } });
    const env = { DB: db, ARCHIVE_ORIGIN: githubOrigin, GITHUB_CLIENT_ID: 'local-test-client', GITHUB_CLIENT_SECRET: 'local-test-secret' };
    const errors = [];
    async function context() {
      const ctx = await browser.newContext({ viewport: { width, height: mobile ? 844 : 1000 }, isMobile: mobile, hasTouch: mobile });
      await ctx.setOffline(true);
      const navigate = (route, url) => route.fulfill({ status: 200, contentType: 'text/html', body: '<script>location.replace(' + JSON.stringify(url).replaceAll('<', '\\u003c') + ')</script>' });
      await ctx.route('**/*', async route => {
        const req = route.request(), url = new URL(req.url());
        if (url.origin === 'https://github.com' && url.pathname === '/login/oauth/authorize') {
          assert.equal(url.searchParams.get('scope'), '');
          return navigate(route, githubOrigin + '/api/auth/github/callback?code=local-code&state=' + url.searchParams.get('state'));
        }
        if (url.origin !== githubOrigin) { errors.push('Unexpected network target: ' + url.origin); return route.abort(); }
        const requestHeaders = { ...req.headers(), cookie: (await ctx.cookies(url.href)).map(c => c.name + '=' + c.value).join('; ') };
        const response = await handler(new Request(url, { method: req.method(), headers: requestHeaders, ...(['GET', 'HEAD'].includes(req.method()) ? {} : { body: req.postDataBuffer() }) }), env);
        // Route fulfillment has a single-value header map. Apply Set-Cookie to
        // the isolated jar explicitly; server tests check all cookie attributes.
        for (const raw of response.headers.getSetCookie()) {
          const [pair, ...attributes] = raw.split(';').map(s => s.trim()), i = pair.indexOf('=');
          const name = pair.slice(0, i), value = pair.slice(i + 1);
          const age = attributes.find(s => s.startsWith('Max-Age='))?.slice(8);
          if (Number(age) === 0) await ctx.clearCookies({ name });
          else await ctx.addCookies([{ name, value, url: githubOrigin + '/', httpOnly: true, secure: true, sameSite: 'Lax', ...(age ? { expires: Date.now() / 1000 + Number(age) } : {}) }]);
        }
        const headers = Object.fromEntries([...response.headers].filter(([key]) => key !== 'set-cookie'));
        // Keep navigation requests interceptable instead of using a real HTTP
        // redirect chain. Offline mode independently blocks all network escape.
        if (response.status === 303) return navigate(route, response.headers.get('Location'));
        return route.fulfill({ status: response.status, headers, body: Buffer.from(await response.arrayBuffer()) });
      });
      const page = await ctx.newPage();
      page.on('pageerror', error => errors.push(error.message));
      page.on('dialog', dialog => dialog.accept());
      return { ctx, page };
    }
    const first = await context(), page = first.page;
    await page.goto(githubOrigin + '/course/ch03-contract.html');
    if (mobile) {
      await page.locator('article > p[data-note-block]').first().tap();
      await page.getByRole('toolbar', { name: '선택 문장 작업' }).getByRole('button', { name: '메모 남기기', exact: true }).tap();
    } else await page.locator('.note-marker').first().click();
    await page.getByRole('textbox', { name: '표시할 이름', exact: true }).fill('연결 전 독자 ' + surface);
    await page.getByRole('button', { name: '이름 설정', exact: true }).click();
    if (!await page.getByRole('textbox', { name: '메모', exact: true }).count()) await page.locator('.note-add').getByRole('button', { name: '＋ 메모', exact: true }).click();
    const original = 'GitHub 연결 전 메모 ' + surface;
    await page.getByRole('textbox', { name: '메모', exact: true }).fill(original);
    await page.locator('.book-collab-body').getByRole('button', { name: '메모 남기기', exact: true }).click();
    await page.getByText(original, { exact: true }).waitFor();
    const before = await db.prepare('SELECT * FROM threads WHERE body=?').bind(original).first();
    assert.equal(await page.locator('.book-collab-auth').getByText('GitHub 사용자명이 메모에 공개됩니다. 연결하면 이 브라우저의 기존 메모·답글·수정 제안도 GitHub 계정과 공개적으로 연결됩니다. 이름만으로 계속 참여할 수도 있습니다.', { exact: true }).isVisible(), true, 'Public GitHub identity and existing-note linkage must be visible before connecting.');
    await page.getByRole('button', { name: 'GitHub 계정 연결', exact: true }).click();
    await page.locator('.book-collab-auth .note-github').waitFor();
    await page.getByText(original, { exact: true }).waitFor();
    const linked = await db.prepare('SELECT * FROM threads WHERE id=?').bind(before.id).first();
    assert.equal(linked.author_id, before.author_id);
    assert.equal(linked.updated_at, before.updated_at);
    assert.equal(linked.body, original);
    assert.equal(await page.getByRole('button', { name: '모든 기기에서 로그아웃', exact: true }).count(), 1);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await page.screenshot({ path: 'build/qa/github-' + surface + '.png' });

    const second = await context(), other = second.page;
    await other.goto(githubOrigin + '/course/ch03-contract.html');
    // Wait for the note count so this also covers the settled, non-empty dock.
    await other.waitForFunction(() => /^메모 · 제안 \d+$/.test(document.querySelector('.book-collab-toggle')?.textContent || ''));
    await other.getByRole('button', { name: /^메모 · 제안(?: \d+)?$/ }).click();
    await other.getByRole('button', { name: 'GitHub으로 로그인', exact: true }).click();
    await other.locator('.book-collab-auth .note-github').waitFor();
    const thread = other.locator('.book-collab-thread').filter({ hasText: original });
    await thread.getByRole('button', { name: '수정', exact: true }).click();
    const edited = '다른 기기에서 수정 ' + surface;
    await other.getByRole('textbox', { name: '수정할 내용', exact: true }).fill(edited);
    await other.getByRole('button', { name: '수정 저장', exact: true }).click();
    await other.getByText(edited, { exact: true }).waitFor();
    await other.getByRole('button', { name: '모든 기기에서 로그아웃', exact: true }).click();
    await other.getByRole('textbox', { name: '표시할 이름', exact: true }).waitFor();
    await page.reload();
    await page.waitForFunction(() => /^메모 · 제안 \d+$/.test(document.querySelector('.book-collab-toggle')?.textContent || ''));
    await page.getByRole('button', { name: /^메모 · 제안(?: \d+)?$/ }).click();
    await page.getByRole('textbox', { name: '표시할 이름', exact: true }).waitFor();
    const signedOut = page.locator('.book-collab-thread').filter({ hasText: edited });
    await signedOut.waitFor();
    assert.equal(await signedOut.getByRole('button', { name: '수정', exact: true }).count(), 0);
    assert.equal((await db.prepare('SELECT body FROM threads WHERE id=?').bind(before.id).first()).body, edited);
    assert.deepEqual(errors, []);
    evidence.push({ surface, viewport: width, provider: 'mocked; all network intercepted', preserved_author_id: true, preserved_edit_timestamp_on_link: true, cross_device_edit: true, all_device_logout: true, no_horizontal_overflow: true, browser_errors: errors });
    await first.ctx.close(); await second.ctx.close();
  }
  await writeFile('build/qa/github-ui.json', JSON.stringify(evidence, null, 2));
  console.log('GitHub browser flow passed: desktop + mobile, mocked provider, no external requests.');
} finally { await browser.close(); await mf.dispose(); }
