import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { Miniflare } from 'miniflare';

test('workerd and SQLite confirm one issue after concurrent requests and a recheck', async () => {
  const origin = 'https://maokami.github.io';
  const originPath = '/vliw-compiler-book-public/course/locations/ch02-machine.json';
  const issuePath = '/repos/Maokami/vliw-compiler-book-public/issues';
  const revision = 'a'.repeat(40);
  const anchor = 'overlap-reservations';
  const issueURL = 'https://github.com/Maokami/vliw-compiler-book-public/issues/18';
  const slug = 'vliw-reader-intake-synthetic';
  const config = await readFile(new URL('../reader-intake/wrangler.toml', import.meta.url), 'utf8');
  const {privateKey} = await crypto.subtle.generateKey({
    name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: Uint8Array.of(1, 0, 1), hash: 'SHA-256',
  }, true, ['sign', 'verify']);
  const privateBytes = Buffer.from(await crypto.subtle.exportKey('pkcs8', privateKey)).toString('base64');
  const calls = [];
  let writes = 0;
  async function outboundService(request) {
    const url = new URL(request.url);
    calls.push(request.method + ' ' + url.origin + url.pathname);
    if (url.href === 'https://challenges.cloudflare.com/turnstile/v0/siteverify') {
      return Response.json({success: true, hostname: 'maokami.github.io', action: 'vliw-feedback'});
    }
    if (url.href === origin + originPath) return Response.json({revision, anchors: [anchor]});
    if (url.href === 'https://api.github.com/app/installations/1/access_tokens') {
      return Response.json({token: 'synthetic-installation'}, {status: 201});
    }
    if (url.origin === 'https://api.github.com' && url.pathname === issuePath) {
      if (request.method === 'GET') return Response.json([]);
      assert.equal(request.method, 'POST');
      writes++;
      const issue = await request.json();
      return Response.json({...issue, number: 18, html_url: issueURL, user: {login: slug + '[bot]', type: 'Bot'},
        labels: issue.labels.map(name => ({name}))}, {status: 201});
    }
    throw new Error('Unexpected fixture request to ' + url.origin + url.pathname);
  }
  const runtime = new Miniflare({
    modules: true,
    scriptPath: fileURLToPath(new URL('../reader-intake/worker.mjs', import.meta.url)),
    compatibilityDate: config.match(/compatibility_date = "([^"]+)"/)[1],
    durableObjects: {INTAKE: {className: 'ReaderIntake', useSQLite: true}},
    ratelimits: {INTAKE_RATE: {namespace_id: '107', simple: {limit: 8, period: 60}}},
    outboundService,
    bindings: {
      TURNSTILE_SECRET: 'synthetic', GITHUB_APP_CLIENT_ID: 'synthetic', GITHUB_INSTALLATION_ID: '1',
      GITHUB_APP_SLUG: slug, GITHUB_APP_PRIVATE_KEY: '-----BEGIN PRIVATE KEY-----\n' + privateBytes + '\n-----END PRIVATE KEY-----',
    },
  });
  try {
    const submission = {id: crypto.randomUUID(), mode: 'question', language: 'en', chapter: 'ch02-machine',
      anchor, revision, title: 'Synthetic issue', text: 'Do the intervals overlap?', quote: '', consent: true};
    const submit = async (token, retry = false) => {
      const res = await runtime.dispatchFetch('https://vliw-reader-intake.example.workers.dev/submit', {
        method: 'POST', headers: {'Origin': origin, 'Content-Type': 'application/json', 'CF-Connecting-IP': '192.0.2.1'},
        body: JSON.stringify({...submission, token, retry}),
      });
      return res.json();
    };
    const first = await Promise.all([submit('first'), submit('concurrent')]);
    const receipt = {status: 'received', number: 18, url: issueURL};
    assert.ok(first.some(result => result.status === 'received'), JSON.stringify({first, calls}));
    assert.deepEqual(await submit('retry', true), receipt);
    assert.equal(writes, 1);
  } finally {
    await runtime.dispose();
  }
});
