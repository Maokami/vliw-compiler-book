import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir, readFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const origin = 'https://maokami.github.io';
const project = origin + '/vliw-compiler-book';
const repo = 'https://github.com/Maokami/vliw-compiler-book';
const endpoint = 'https://vliw-reader-intake.example.workers.dev/submit';
const chapter = project + '/course/ch02-machine.html';
const localName = 'build/pages/course/ch02-machine.html';
const build = variables => execFileSync('python3', ['tools/build_pages.py'], {
  env: {...process.env, READER_INTAKE_ENDPOINT: '', READER_INTAKE_SITEKEY: '', ...variables},
});
build();
const fallback = await readFile(localName, 'utf8');
build({READER_INTAKE_ENDPOINT: endpoint, READER_INTAKE_SITEKEY: 'test_site_key'});
await mkdir('build/qa', {recursive: true});

const browser = await chromium.launch(process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {});
try {
  for (const mobile of [false, true]) {
    const size = mobile ? 'mobile' : 'desktop';
    const context = await browser.newContext({
      viewport: mobile ? {width: 390, height: 844} : {width: 1440, height: 1000},
      isMobile: mobile, hasTouch: mobile,
    });
    await context.route('**/*', route => route.abort());
    await context.route(project + '/**', async route => {
      const path = route.request().url().slice(project.length);
      return route.fulfill({path: 'build/pages' + path});
    });
    await context.route('https://challenges.cloudflare.com/**', route => route.fulfill({
      contentType: 'application/javascript',
      body: `window.turnstile = {
        render(node, options) {
          node.dataset.language = options.language;
          this.options = options;
          queueMicrotask(() => options.callback('token-' + options.language));
          return 'widget';
        },
        reset() { queueMicrotask(() => this.options.callback('renewed-token')); },
        remove() {},
      };`,
    }));
    const requests = [];
    await context.route(endpoint, async route => {
      requests.push(route.request().postDataJSON());
      if (requests.length === 1) {
        if (mobile) return route.abort('connectionreset');
        return route.fulfill({status: 429, json: {status: 'not_sent', reason: 'limit'}});
      }
      return route.fulfill({json: {status: 'received', number: 18, url: repo + '/issues/18'}});
    });
    const api = 'https://api.github.com/repos/Maokami/vliw-compiler-book';
    const questionLabels = [{name: 'textbook feedback'}, {name: 'question'}];
    const issuePages = [];
    const nextPageHeaders = url => ({
      link: '<' + url.href + '>; rel="next"',
      'access-control-allow-origin': origin,
      'access-control-expose-headers': 'Link',
    });
    await context.route(api + '/issues?*', route => {
      const url = new URL(route.request().url());
      assert.equal(url.searchParams.get('labels'), 'textbook feedback,question');
      const pageNumber = Number(url.searchParams.get('page') || 1);
      issuePages.push(pageNumber);
      if (pageNumber === 1) {
        url.searchParams.set('page', '2');
        return route.fulfill({
          headers: nextPageHeaders(url),
          json: Array.from({length: 100}, (_, i) => ({
            number: i + 100, title: '[ch01-ilp] Different chapter ' + i, labels: questionLabels,
          })),
        });
      }
      assert.equal(pageNumber, 2);
      const receipt = {number: 18, title: '[ch02-machine] ' + (mobile ? '표기 정정' : 'Scheduling question'),
        labels: mobile ? [{name: 'textbook feedback'}] : questionLabels};
      url.searchParams.set('page', '3');
      const headers = mobile ? {} : nextPageHeaders(url);
      return route.fulfill({headers, json: [
        ...(requests.length >= 2 ? [receipt] : []),
        {number: 19, title: '[ch02-machine] 다음 질문', labels: questionLabels},
        {number: 21, title: '[ch02-machine] Correct spelling', labels: [{name: 'textbook feedback'}]},
        {number: 22, title: '[ch01-ilp] Different chapter', labels: questionLabels},
      ]});
    });
    const discussionRequests = [];
    await context.route(api + '/discussions?*', route => {
      discussionRequests.push(route.request().url());
      return route.fulfill({status: 404, json: {message: 'Not Found'}});
    });
    let page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(chapter);
    let visibleForm = page.locator('.reader-intake[open]');
    const button = visibleForm.locator('[type="submit"]');
    const tapOrClick = locator => mobile ? locator.tap() : locator.click();
    let discussion = page.locator('#chapter-discussion');
    let recent = discussion.locator('#chapter-questions');
    if (mobile) {
      await page.locator('#choose-passage').tap();
      await page.locator('#overlap-reservations').tap();
      await page.locator('.passage-actions').getByRole('link', {name: '수정 제안'}).tap();
      assert.match(await visibleForm.locator('.intake-location').getAttribute('href'), /#overlap-reservations$/);
      assert.ok((await visibleForm.locator('blockquote').textContent()).trim());
    } else {
      await tapOrClick(discussion.locator('summary'));
      await recent.getByRole('link', {name: '다음 질문'}).waitFor();
      assert.equal(await recent.getByRole('link', {name: 'Scheduling question'}).count(), 0);
      const chapterButton = page.locator('.reader-compose [data-compose="question"]');
      await tapOrClick(chapterButton);
      await visibleForm.locator('select').selectOption('en');
      assert.equal(await visibleForm.locator('h2').textContent(), 'Ask a question');
      await visibleForm.locator('.intake-challenge[data-language="en"]').waitFor({state: 'attached'});
    }
    await visibleForm.locator('[name="subject"]').fill(mobile ? '표기 정정' : 'Scheduling question');
    await visibleForm.locator('[name="message"]').fill(mobile ? '이 표기를 설명해 주세요.' : 'Why do these intervals overlap?');
    assert.equal(await button.isEnabled(), false);
    await visibleForm.locator('[name="consent"]').check();
    const bounds = await visibleForm.boundingBox();
    const viewport = page.viewportSize();
    assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= viewport.width);
    assert.ok(bounds.y >= 0 && bounds.y + bounds.height <= viewport.height);
    await page.screenshot({path: 'build/qa/pages-intake-' + size + '.png'});
    await tapOrClick(button);
    if (mobile) {
      await visibleForm.getByText(/접수 결과를 확인하지 못했습니다/).waitFor();
      assert.equal(await visibleForm.locator('[name="message"]').isDisabled(), true);
      // Verify P2 fix: saving draft & closing after in-flight loss persists attempt UUID across a brand-new tab!
      await visibleForm.locator('.intake-close').tap();
      await visibleForm.locator('.save-close-draft').waitFor();
      await visibleForm.locator('.save-close-draft').tap();
      assert.equal(await visibleForm.count(), 0);

      const freshTab = await context.newPage();
      await page.close();
      page = freshTab;
      visibleForm = page.locator('.reader-intake[open]');
      discussion = page.locator('#chapter-discussion');
      recent = discussion.locator('#chapter-questions');
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(chapter);
      assert.equal(await page.evaluate(() => sessionStorage.length), 0);
      const resumeBtn = page.locator('.reader-draft-resume button');
      await resumeBtn.waitFor();
      await resumeBtn.tap();
      await visibleForm.waitFor();
      assert.equal(await visibleForm.locator('[name="message"]').isDisabled(), true);
      assert.equal(await visibleForm.locator('[name="message"]').inputValue(), '이 표기를 설명해 주세요.');
      assert.match(await visibleForm.locator('.intake-location').getAttribute('href'), /#overlap-reservations$/);
      assert.equal(await visibleForm.locator('[type="submit"]').textContent(), '이 접수 다시 확인');
      await visibleForm.locator('.intake-challenge[data-language="ko"]').waitFor({state: 'attached'});
      await visibleForm.locator('[type="submit"]').tap();
      const freshIssue = visibleForm.getByRole('link', {name: '#18'});
      await freshIssue.waitFor();
      assert.equal(await freshIssue.getAttribute('href'), repo + '/issues/18');
      assert.equal(await page.evaluate(() => Object.keys(localStorage).some(k => k.startsWith('vliw-composer-draft:'))), false);
    } else {
      await visibleForm.getByText(/submission limit was reached/).waitFor();
      assert.equal(await visibleForm.locator('[name="message"]').isEnabled(), true);
      assert.equal(await visibleForm.locator('[name="message"]').inputValue(), 'Why do these intervals overlap?');
      await tapOrClick(button);
      const issue = visibleForm.getByRole('link', {name: '#18'});
      await issue.waitFor();
      assert.equal(await issue.getAttribute('href'), repo + '/issues/18');
    }
    assert.equal(page.url(), chapter);
    assert.equal(requests.length, 2);
    assert.equal(requests[1].language, mobile ? 'ko' : 'en');
    assert.equal(requests[1].mode, mobile ? 'correction' : 'question');
    assert.equal(requests[1].anchor, mobile ? 'overlap-reservations' : 'chapter-start');
    assert.equal(requests[0].id === requests[1].id, mobile);
    assert.equal(requests[1].retry, mobile);
    assert.equal(await page.evaluate(() => Object.keys(sessionStorage).some(key => key.startsWith('vliw-feedback:'))), false);
    assert.deepEqual(errors, []);
    await tapOrClick(visibleForm.locator('.intake-close'));
    if (mobile) await tapOrClick(discussion.locator('summary'));
    await recent.getByRole('link', {name: '다음 질문'}).waitFor();
    assert.deepEqual(discussionRequests, []);
    const discussionsURL = new URL(await discussion.getByRole('link', {name: 'GitHub Discussions 보기'}).getAttribute('href'));
    assert.equal(discussionsURL.origin + discussionsURL.pathname, repo + '/discussions');
    assert.equal(discussionsURL.searchParams.get('discussions_q'), '"[ch02-machine]"');
    assert.ok(issuePages.includes(2));
    assert.ok(issuePages.every(number => number <= 2));
    if (!mobile) {
      const newQuestion = recent.getByRole('link', {name: 'Scheduling question'});
      await newQuestion.waitFor();
      assert.equal(await newQuestion.getAttribute('href'), repo + '/issues/18');
      assert.match(await discussion.locator('[role="status"]').textContent(), /최근 두 페이지/);
    }
    assert.equal(await recent.getByText(/표기 정정|Correct spelling|Different chapter/).count(), 0);
    const issueSearch = new URL(await discussion.getByRole('link', {name: 'GitHub에서 교재 접수 질문 보기'}).getAttribute('href'));
    assert.equal(issueSearch.searchParams.get('q'), 'is:issue "[ch02-machine]" in:title label:"textbook feedback" label:question');

    if (!mobile) {
      const status = discussion.locator('[role="status"]');
      const refresh = discussion.getByRole('button', {name: '새로 고침'});
      await page.route(api + '/issues?*', route => route.fulfill({json: []}));
      await refresh.click();
      await status.getByText('이 장의 최근 질문을 찾지 못했습니다.').waitFor();
      assert.equal(await recent.getByRole('link').count(), 0);

      await page.route(api + '/issues?*', route => {
        const url = new URL(route.request().url());
        if (url.searchParams.get('page') === '2') return route.fulfill({status: 503, json: {}});
        url.searchParams.set('page', '2');
        const row = {number: 42, title: '[ch02-machine]', labels: questionLabels};
        return route.fulfill({headers: nextPageHeaders(url), json: [
          row, row, {...row, number: 43, pull_request: {}}, {...row, number: 44, labels: []},
        ]});
      });
      await refresh.click();
      await status.getByText(/일부 질문 목록을 불러오지 못했습니다/).waitFor();
      const partial = recent.getByRole('link');
      assert.equal(await partial.count(), 1);
      assert.equal(await partial.textContent(), '질문 #42');
      assert.equal(await partial.getAttribute('href'), repo + '/issues/42');
    }

    await page.route(chapter, route => route.fulfill({contentType: 'text/html', body: fallback}));
    await page.goto(chapter);
    assert.equal(await page.locator('.reader-compose').count(), 0);
    await tapOrClick(page.locator('#choose-passage'));
    await tapOrClick(page.locator('#overlap-reservations'));
    const menu = page.locator('.passage-actions');
    const discussionURL = new URL(await menu.getByRole('link', {name: '질문하기'}).getAttribute('href'));
    const correctionURL = new URL(await menu.getByRole('link', {name: '수정 제안'}).getAttribute('href'));
    assert.equal(discussionURL.origin + discussionURL.pathname, repo + '/discussions/new');
    assert.equal(correctionURL.origin + correctionURL.pathname, repo + '/issues/new');
    assert.ok(discussionURL.searchParams.get('body').includes(chapter + '#overlap-reservations'));
    await context.close();
  }
} finally {
  await browser.close();
  build();
}
console.log('Pages intake desktop EN / touch 390×844 KO and GitHub fallback passed');
