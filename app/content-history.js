import { PAGE_ALIASES, pageNames } from './page-aliases.js';
const SHA = /^[a-f0-9]{40}$/;
const REVISION = /^[a-f0-9]{64}$/;
const PAGE = /^[A-Za-z0-9_-]+\.html$/;
const UUID = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const fail = (text, status = 400) => { throw new Response(text, { status }); };
// Number public book editions, not deployments. Ordered chapter fingerprints
// make a CSS-only release share its edition; reverting content is a new step.
const EDITIONS = `WITH fingerprints AS (
  SELECT r.*, (SELECT group_concat(piece,'') FROM (
    SELECT v.page || ':' || v.content_hash || '|' AS piece FROM content_page_versions v
    WHERE v.source_commit=r.source_commit ORDER BY v.page
  )) AS fingerprint FROM content_releases r
), steps AS (
  SELECT *, CASE WHEN fingerprint=LAG(fingerprint) OVER (ORDER BY sequence,source_commit) THEN 0 ELSE 1 END AS step FROM fingerprints
), editions AS (
  SELECT *, SUM(step) OVER (ORDER BY sequence,source_commit) AS edition_number FROM steps
)`;
export function validEditionNotes(notes) {
  return notes === undefined || (!!notes && typeof notes === 'object' && !Array.isArray(notes) && Object.keys(notes).length <= 80 && Object.entries(notes).every(([page, note]) =>
    PAGE.test(page) && note && Object.keys(note).sort().join(',') === 'content_hash,feedback,summary' && REVISION.test(note.content_hash) && typeof note.summary === 'string' && note.summary.length <= 600 && Array.isArray(note.feedback) && note.feedback.length <= 5 && note.feedback.every(f => f && Object.keys(f).sort().join(',') === 'id,page' && UUID.test(f.id) && PAGE.test(f.page))));
}
export function articleOf(source) {
  return source?.match(/<article\b[^>]*>[\s\S]*?<\/article>/)?.[0] || null;
}
export async function chapterRecords(data) {
  const records = [];
  for (const page of data.pages) {
    const html = data.assets['/course/' + page], article = articleOf(html);
    if (!article) continue;
    const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(article));
    const hash = Array.from(new Uint8Array(bytes), n => n.toString(16).padStart(2, '0')).join('');
    const title = (html.match(/<title>([\s\S]*?)<\/title>/)?.[1] || page).replace(/<[^>]*>/g, '').slice(0, 300);
    const note = data.notes?.[page]?.content_hash === hash ? data.notes[page] : null;
    records.push({ page, hash, title, summary: note?.summary || '', feedback: note?.feedback || [] });
  }
  return records;
}
export async function historyStatements(db, data, metadata, onlyCurrent = false) {
  // Only the authenticated publisher calls this. No reader records are changed.
  const guard = onlyCurrent ? ' WHERE EXISTS(SELECT 1 FROM content_state WHERE id=\'current\' AND source_commit=?)' : '';
  const args = [metadata.source_commit, metadata.object_key, metadata.revision, metadata.sequence, metadata.published_at];
  if (onlyCurrent) args.push(metadata.source_commit);
  const statements = [db.prepare('INSERT OR IGNORE INTO content_releases(source_commit,object_key,revision,sequence,published_at) SELECT ?,?,?,?,?' + guard).bind(...args)];
  for (const record of await chapterRecords(data)) {
    const values = [record.page, metadata.source_commit, record.hash, record.title, record.summary, JSON.stringify(record.feedback)];
    if (onlyCurrent) values.push(metadata.source_commit);
    statements.push(db.prepare('INSERT OR IGNORE INTO content_page_versions(page,source_commit,content_hash,title,summary,feedback_json) SELECT ?,?,?,?,?,?' + guard).bind(...values));
  }
  return statements;
}
function params(request, allowed) {
  const p = new URL(request.url).searchParams;
  if ([...p.keys()].some(k => !allowed.includes(k) || p.getAll(k).length !== 1)) fail('변경 이력 인자를 확인해 주세요.');
  if (!PAGE.test(p.get('page') || '')) fail('장을 확인해 주세요.');
  return p;
}
export async function loadEdition(env, commit) {
  if (!SHA.test(commit) || !env.DB || !env.BUCKET) fail('게시된 판을 찾을 수 없습니다.', 404);
  const row = await env.DB.prepare('SELECT * FROM content_releases WHERE source_commit=?').bind(commit).first();
  if (!row) fail('게시된 판을 찾을 수 없습니다.', 404);
  const object = await env.BUCKET.get(row.object_key);
  if (!object) fail('게시본을 불러올 수 없습니다.', 503);
  return { ...await object.json(), published_at: row.published_at };
}
export async function historyAPI(request, env, book, aliases = PAGE_ALIASES) {
  const path = new URL(request.url).pathname;
  if (request.method !== 'GET' || !['/api/content/history', '/api/content/version', '/api/content/original'].includes(path)) return null;
  if (!env.DB || !env.BUCKET) return Response.json({ versions: [], ready: false });
  // A renamed chapter reads the rows and archived assets of its earlier names.
  const names = page => pageNames(page, book.pages, env.DB, aliases), marks = list => list.map(() => '?').join(',');
  if (path === '/api/content/history') {
    const p = params(request, ['page', 'before', 'at', 'revision']);
    if (p.has('at') && !SHA.test(p.get('at'))) fail('판을 확인해 주세요.');
    if (p.has('revision') && (!REVISION.test(p.get('revision')) || p.has('at'))) fail('판을 확인해 주세요.');
    let before = [Number.MAX_SAFE_INTEGER, 'f'.repeat(40)];
    if (p.has('before')) {
      const match = /^(\d{1,16}):([a-f0-9]{40})$/.exec(p.get('before'));
      if (!match || !Number.isSafeInteger(Number(match[1]))) fail('이력 위치를 확인해 주세요.');
      before = [Number(match[1]), match[2]];
    }
    // Keep every published snapshot, but omit CSS/server-only and other-chapter
    // releases from this chapter's list. A revert remains a new visible event.
    // Each row keeps the file name of its edition; one row per edition is read.
    const pages = await names(p.get('page'));
    const rows = (await env.DB.prepare(`${EDITIONS}, versions AS (
      SELECT v.page,v.content_hash,v.title,v.summary,v.feedback_json,r.source_commit,r.revision,r.sequence,r.published_at,r.edition_number,
      LAG(v.content_hash) OVER (ORDER BY r.sequence,r.source_commit) AS previous_hash
      FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY source_commit ORDER BY page<>?, page) AS pick FROM content_page_versions WHERE page IN (${marks(pages)})) v
      JOIN editions r USING(source_commit) WHERE v.pick=1
    ) SELECT * FROM versions WHERE (previous_hash IS NULL OR previous_hash<>content_hash)
      AND (sequence<? OR (sequence=? AND source_commit<?)) ORDER BY sequence DESC,source_commit DESC LIMIT 21`)
      .bind(p.get('page'), ...pages, before[0], before[0], before[1]).all()).results;
    const versions = rows.slice(0, 20).map(({ feedback_json, ...row }) => ({ ...row, feedback: JSON.parse(feedback_json) })), last = versions.at(-1);
    const viewedCommit = p.has('revision') ? (await env.DB.prepare('SELECT source_commit FROM content_releases WHERE revision=? ORDER BY sequence DESC,source_commit DESC LIMIT 1').bind(p.get('revision')).first())?.source_commit || '' : p.get('at') || book.source_commit || '';
    const numbers = (await env.DB.prepare(EDITIONS + ' SELECT source_commit,edition_number FROM editions WHERE source_commit IN (?,?)')
      .bind(book.source_commit || '', viewedCommit).all()).results;
    const latest = numbers.find(v => v.source_commit === book.source_commit)?.edition_number || null;
    const viewed = numbers.find(v => v.source_commit === viewedCommit)?.edition_number;
    if (p.has('at') && !viewed) fail('게시된 판을 찾을 수 없습니다.', 404);
    return Response.json({ ready: true, page: p.get('page'), current_source_commit: book.source_commit || null,
      edition: { number: viewed || null, latest, is_latest: !!viewed && viewed === latest },
      versions, next: rows.length > 20 ? last.sequence + ':' + last.source_commit : null });
  }
  if (path === '/api/content/original') {
    const p = params(request, ['page', 'revision']);
    if (!REVISION.test(p.get('revision') || '')) fail('판을 확인해 주세요.');
    const row = await env.DB.prepare('SELECT source_commit FROM content_releases WHERE revision=? ORDER BY sequence DESC LIMIT 1').bind(p.get('revision')).first();
    // Archived URLs use the file name that edition published.
    const pages = await names(p.get('page'));
    const stored = row && pages.length > 1 ? await env.DB.prepare(`SELECT page FROM content_page_versions WHERE source_commit=? AND page IN (${marks(pages)}) ORDER BY page<>?, page LIMIT 1`).bind(row.source_commit, ...pages, p.get('page')).first() : null;
    return Response.json({ url: row ? '/editions/' + row.source_commit + '/course/' + (stored?.page || p.get('page')) : null });
  }
  const p = params(request, ['page', 'version']);
  const edition = await loadEdition(env, p.get('version') || '');
  const article = (await names(p.get('page'))).map(page => articleOf(edition.assets['/course/' + page])).find(Boolean);
  if (!article) fail('이 판에는 해당 장이 없습니다.', 404);
  return Response.json({ source_commit: edition.source_commit, revision: edition.revision, published_at: edition.published_at, article });
}
