import assets from '../build/assets.json' with { type: 'json' };
import corpus from '../build/corpus.json' with { type: 'json' };
import { reader, createReader, cookie } from './session.js';
const json = (value, status = 200, headers = {}) => Response.json(value, { status, headers: { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', ...headers } });
const pages = new Set(corpus.sections.map(s => s.page));
const clean = (value, max) => typeof value === 'string' && value.trim().length > 0 && value.length <= max;
function problem(message, status = 400) { throw new Response(message, { status }); }
export function validateAnchor(a) {
  return a && clean(a.exact, 2000) && typeof a.prefix === 'string' && a.prefix.length <= 48 && typeof a.suffix === 'string' && a.suffix.length <= 48 && Number.isInteger(a.start) && Number.isInteger(a.end) && a.start >= 0 && a.end - a.start === a.exact.length && typeof a.section === 'string' && a.section.length < 150;
}
async function body(request) {
  if (!request.headers.get('content-type')?.includes('application/json')) problem('JSON 형식이 필요합니다.', 415);
  if (!request.body) problem('입력이 필요합니다.');
  const chunks = []; let size = 0; const stream = request.body.getReader();
  while (true) { const { done, value } = await stream.read(); if (done) break; size += value.byteLength; if (size > 20000) { await stream.cancel(); problem('입력이 너무 깁니다.', 413); } chunks.push(value); }
  const bytes = new Uint8Array(size); let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
  try { return JSON.parse(new TextDecoder().decode(bytes)); } catch { problem('입력 형식을 확인해 주세요.'); }
}
export async function allowance(db, key, limit) {
  return !!await db.prepare('INSERT INTO usage(key,count) VALUES(?,1) ON CONFLICT(key) DO UPDATE SET count=count+1 WHERE count < ? RETURNING count').bind(key, limit).first();
}
export function retrieve(page, question, selected) {
  const words = [...new Set((question + ' ' + selected).toLowerCase().match(/[\p{L}\p{N}_]{2,}/gu) || [])].slice(0, 100);
  return corpus.sections.filter(s => s.page === page || /^(?:ch\d{2}-|ap[A-Z]-|14-lab\.|index\.|references\.|cheatsheet\.)/.test(s.page)).map(s => {
    const lower = s.text.toLowerCase();
    return { ...s, score: (s.page === page ? 3 : 0) + words.reduce((n, w) => n + (lower.includes(w) ? 1 : 0), 0) };
  }).sort((a, b) => b.score - a.score).slice(0, 3).map((s, i) => ({ id: 'S' + (i + 1), page: s.page, section: s.section, title: s.title, text: s.text }));
}
export function makeHandler() {
  return async function handle(request, env) {
    const url = new URL(request.url), path = url.pathname;
    try {
      if (path === '/api/config' && request.method === 'GET') return json({ revision: corpus.revision, commentsReady: !!env.DB, mode: 'open' });
      if (path.startsWith('/api/')) {
        if (request.method !== 'GET' && request.headers.get('Origin') !== url.origin) problem('요청 출처를 확인할 수 없습니다.', 403);
        if (path === '/api/context' && request.method === 'POST') {
          const data = await body(request);
          if (!pages.has(data.page) || !validateAnchor(data.anchor) || !clean(data.question, 2000)) problem('질문과 선택 문장을 확인해 주세요.');
          return json({ revision: corpus.revision, sources: retrieve(data.page, data.question, data.anchor.exact) });
        }
        if (!env.DB) problem('메모 저장소를 준비하고 있습니다.', 503);
        const day = new Date().toISOString().slice(0, 10);
        if (path === '/api/session' && request.method === 'POST') {
          const data = await body(request);
          if (!clean(data.name, 40)) problem('표시할 이름을 40자 이내로 입력해 주세요.');
          if (!await allowance(env.DB, `sessions:${day}`, 1000)) problem('오늘은 이름을 더 등록할 수 없습니다.', 429);
          const made = await createReader(request, env.DB, data.name.trim());
          return json(made.user, 201, { 'Set-Cookie': made.cookie });
        }
        if (path === '/api/session' && request.method === 'DELETE') return json({ ok: true }, 200, { 'Set-Cookie': cookie(request, '', 0) });
        if (path === '/api/me' && request.method === 'GET') return json(await reader(request, env.DB));
        if (path === '/api/threads' && request.method === 'GET') {
          const page = url.searchParams.get('page'); if (!pages.has(page)) problem('장을 확인해 주세요.');
          const rows = (await env.DB.prepare('SELECT * FROM threads WHERE page=? ORDER BY created_at LIMIT 500').bind(page).all()).results;
          const replies = (await env.DB.prepare('SELECT replies.* FROM replies JOIN threads ON threads.id=replies.thread_id WHERE threads.page=? ORDER BY replies.created_at LIMIT 2000').bind(page).all()).results;
          return json({ threads: rows.map(t => ({ ...t, anchor: JSON.parse(t.anchor), replies: replies.filter(r => r.thread_id === t.id) })) });
        }
        if (path === '/api/proposals/export' && request.method === 'GET') {
          const rows = (await env.DB.prepare("SELECT * FROM threads WHERE kind='proposal' AND status='open' ORDER BY created_at LIMIT 500").all()).results;
          return json({ revision: corpus.revision, proposals: rows.map(t => ({ ...t, anchor: JSON.parse(t.anchor) })) });
        }
        if (request.method !== 'GET') {
          const user = await reader(request, env.DB); if (!user) problem('메모를 남길 이름을 먼저 입력해 주세요.', 401);
          if (!await allowance(env.DB, `write:${day}:${user.id}`, 100) || !await allowance(env.DB, `write:${day}:all`, 1000)) problem('오늘 작성 가능한 횟수를 모두 사용했습니다.', 429);
          if (path === '/api/threads' && request.method === 'POST') {
            const data = await body(request);
            if (!pages.has(data.page) || !validateAnchor(data.anchor) || !clean(data.body, 6000) || !['comment', 'proposal'].includes(data.kind) || data.revision !== corpus.revision || (data.kind === 'proposal' && !clean(data.replacement, 6000))) problem('선택 문장과 입력을 확인해 주세요. 새 판이 게시되었다면 새로 열어 주세요.');
            const now = new Date().toISOString(), id = crypto.randomUUID();
            await env.DB.prepare('INSERT INTO threads(id,page,revision,anchor,kind,body,replacement,author_id,author_name,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)').bind(id, data.page, corpus.revision, JSON.stringify(data.anchor), data.kind, data.body, data.kind === 'proposal' ? data.replacement : null, user.id, user.name, now, now).run();
            return json({ id }, 201);
          }
          const reply = path.match(/^\/api\/threads\/([\w-]+)\/replies$/);
          if (reply && request.method === 'POST') {
            const data = await body(request); if (!clean(data.body, 6000)) problem('답글을 입력해 주세요.');
            if (!await env.DB.prepare('SELECT id FROM threads WHERE id=?').bind(reply[1]).first()) problem('메모를 찾을 수 없습니다.', 404);
            await env.DB.prepare('INSERT INTO replies(id,thread_id,body,author_id,author_name,created_at) VALUES(?,?,?,?,?,?)').bind(crypto.randomUUID(), reply[1], data.body, user.id, user.name, new Date().toISOString()).run();
            return json({ ok: true }, 201);
          }
          const ownThread = path.match(/^\/api\/threads\/([\w-]+)$/);
          if (ownThread && request.method === 'DELETE') {
            const thread = await env.DB.prepare('SELECT author_id FROM threads WHERE id=?').bind(ownThread[1]).first();
            if (!thread) problem('메모를 찾을 수 없습니다.', 404);
            if (thread.author_id !== user.id) problem('이 브라우저에서 작성한 메모만 삭제할 수 있습니다.', 403);
            const other = await env.DB.prepare('SELECT id FROM replies WHERE thread_id=? AND author_id<>? LIMIT 1').bind(ownThread[1], user.id).first();
            if (other) problem('다른 독자의 답글이 있어 바로 삭제할 수 없습니다.', 409);
            await env.DB.batch([env.DB.prepare('DELETE FROM replies WHERE thread_id=?').bind(ownThread[1]), env.DB.prepare('DELETE FROM threads WHERE id=? AND author_id=?').bind(ownThread[1], user.id)]);
            return json({ ok: true });
          }
          // Readers may propose edits; published text is changed through Git review.
          problem('이 변경은 교재 원본의 검토를 거쳐 반영합니다.', 403);
        }
        problem('요청을 찾을 수 없습니다.', 404);
      }
      if (!['GET', 'HEAD'].includes(request.method)) problem('허용되지 않은 요청입니다.', 405);
      if (path === '/' || path === '/course') return Response.redirect(url.origin + '/course/', 302);
      let key = decodeURIComponent(path); if (key.endsWith('/')) key += 'index.html';
      if (!(key in assets) && !key.split('/').at(-1).includes('.')) key += '.html';
      if (!(key in assets)) problem('페이지를 찾을 수 없습니다.', 404);
      const ext = key.split('.').at(-1), type = { html: 'text/html', js: 'text/javascript', css: 'text/css', svg: 'image/svg+xml', json: 'application/json', py: 'text/plain', md: 'text/plain' }[ext] || 'text/plain';
      return new Response(request.method === 'HEAD' ? null : assets[key], { headers: { 'Content-Type': type + '; charset=utf-8', 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'strict-origin-when-cross-origin', 'Content-Security-Policy': "frame-ancestors 'self' https://*.chatgpt.com https://chatgpt.com; object-src 'none'; base-uri 'self'" } });
    } catch (error) {
      if (error instanceof Response) return json({ error: await error.text() }, error.status);
      console.error('Request failed', { path, name: error?.name });
      return json({ error: '요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.' }, 500);
    }
  };
}
export default { fetch: makeHandler() };
