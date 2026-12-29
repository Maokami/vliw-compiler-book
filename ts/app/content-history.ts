import type { D1Database, D1PreparedStatement, R2Bucket } from '../types/ambient.d.ts';
import { PAGE_ALIASES, pageNames, type PageAlias } from './page-aliases.ts';

export interface FeedbackRef {
  id: string;
  page: string;
}

export interface EditionPageNote {
  content_hash: string;
  summary: string;
  feedback: FeedbackRef[];
}

export type EditionNotesMap = Record<string, EditionPageNote>;

export interface EditionData {
  pages: string[];
  assets: Record<string, string>;
  source_commit: string;
  revision: string;
  sequence: number;
  notes?: EditionNotesMap;
}

export interface ReleaseMetadata {
  source_commit: string;
  object_key: string;
  revision: string;
  sequence: number;
  published_at: string;
}

export interface HistoryEnv {
  DB?: D1Database;
  BUCKET?: R2Bucket;
}

export interface ActiveBook {
  assets: Record<string, string>;
  revision: string;
  pages: string[];
  source_commit?: string;
  published_at?: string;
}

interface VersionQueryRow {
  page: string;
  content_hash: string;
  title: string;
  summary: string;
  feedback_json: string;
  source_commit: string;
  revision: string;
  sequence: number;
  published_at: string;
  edition_number: number;
  previous_hash: string | null;
}

const SHA = /^[a-f0-9]{40}$/;
const REVISION = /^[a-f0-9]{64}$/;
const PAGE = /^[A-Za-z0-9_-]+\.html$/;
const UUID = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
function fail(text: string, status: number = 400): never {
  throw new Response(text, { status });
}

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

export function validEditionNotes(notes: unknown): notes is EditionNotesMap | undefined {
  return notes === undefined || (!!notes && typeof notes === 'object' && !Array.isArray(notes) && Object.keys(notes).length <= 80 && Object.entries(notes as Record<string, unknown>).every(([page, rawNote]) => {
    if (!PAGE.test(page) || !rawNote || typeof rawNote !== 'object') return false;
    const note = rawNote as Record<string, unknown>;
    return Object.keys(note).sort().join(',') === 'content_hash,feedback,summary'
      && typeof note.content_hash === 'string' && REVISION.test(note.content_hash)
      && typeof note.summary === 'string' && note.summary.length <= 600
      && Array.isArray(note.feedback) && note.feedback.length <= 5
      && note.feedback.every((f: unknown) => {
        if (!f || typeof f !== 'object') return false;
        const fb = f as Record<string, unknown>;
        return Object.keys(fb).sort().join(',') === 'id,page'
          && typeof fb.id === 'string' && UUID.test(fb.id)
          && typeof fb.page === 'string' && PAGE.test(fb.page);
      });
  }));
}

export function articleOf(source: string | undefined): string | null {
  return source?.match(/<article\b[^>]*>[\s\S]*?<\/article>/)?.[0] || null;
}

export async function chapterRecords(data: EditionData): Promise<Array<{
  page: string;
  hash: string;
  title: string;
  summary: string;
  feedback: FeedbackRef[];
}>> {
  const records: Array<{ page: string; hash: string; title: string; summary: string; feedback: FeedbackRef[] }> = [];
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

export async function historyStatements(
  db: D1Database,
  data: EditionData,
  metadata: ReleaseMetadata,
  onlyCurrent: boolean = false
): Promise<D1PreparedStatement[]> {
  // Only the authenticated publisher calls this. No reader records are changed.
  const guard = onlyCurrent ? " WHERE EXISTS(SELECT 1 FROM content_state WHERE id='current' AND source_commit=?)" : '';
  const args: unknown[] = [metadata.source_commit, metadata.object_key, metadata.revision, metadata.sequence, metadata.published_at];
  if (onlyCurrent) args.push(metadata.source_commit);
  const statements: D1PreparedStatement[] = [
    db.prepare('INSERT OR IGNORE INTO content_releases(source_commit,object_key,revision,sequence,published_at) SELECT ?,?,?,?,?' + guard).bind(...args),
  ];
  for (const record of await chapterRecords(data)) {
    const values: unknown[] = [record.page, metadata.source_commit, record.hash, record.title, record.summary, JSON.stringify(record.feedback)];
    if (onlyCurrent) values.push(metadata.source_commit);
    statements.push(db.prepare('INSERT OR IGNORE INTO content_page_versions(page,source_commit,content_hash,title,summary,feedback_json) SELECT ?,?,?,?,?,?' + guard).bind(...values));
  }
  return statements;
}

function params(request: Request, allowed: string[]): URLSearchParams {
  const p = new URL(request.url).searchParams;
  if ([...p.keys()].some(k => !allowed.includes(k) || p.getAll(k).length !== 1)) fail('변경 이력 인자를 확인해 주세요.');
  if (!PAGE.test(p.get('page') || '')) fail('장을 확인해 주세요.');
  return p;
}

export async function loadEdition(env: HistoryEnv, commit: string): Promise<EditionData & { published_at: string }> {
  if (!SHA.test(commit) || !env.DB || !env.BUCKET) fail('게시된 판을 찾을 수 없습니다.', 404);
  const row = await env.DB.prepare('SELECT * FROM content_releases WHERE source_commit=?').bind(commit).first<ReleaseMetadata>();
  if (!row) fail('게시된 판을 찾을 수 없습니다.', 404);
  const object = await env.BUCKET.get(row.object_key);
  if (!object) fail('게시본을 불러올 수 없습니다.', 503);
  return { ...(await object.json<EditionData>()), published_at: row.published_at };
}

export async function historyAPI(
  request: Request,
  env: HistoryEnv,
  book: ActiveBook,
  aliases: PageAlias[] = PAGE_ALIASES
): Promise<Response | null> {
  const path = new URL(request.url).pathname;
  if (request.method !== 'GET' || !['/api/content/history', '/api/content/version', '/api/content/original'].includes(path)) return null;
  if (!env.DB || !env.BUCKET) return Response.json({ versions: [], ready: false });
  const db = env.DB;
  // A renamed chapter reads the rows and archived assets of its earlier names.
  const names = (page: string) => pageNames(page, book.pages, db, aliases);
  const marks = (list: unknown[]) => list.map(() => '?').join(',');
  if (path === '/api/content/history') {
    const p = params(request, ['page', 'before', 'at', 'revision']);
    const pageParam = p.get('page') || '';
    if (p.has('at') && !SHA.test(p.get('at') || '')) fail('판을 확인해 주세요.');
    if (p.has('revision') && (!REVISION.test(p.get('revision') || '') || p.has('at'))) fail('판을 확인해 주세요.');
    let before: [number, string] = [Number.MAX_SAFE_INTEGER, 'f'.repeat(40)];
    if (p.has('before')) {
      const match = /^(\d{1,16}):([a-f0-9]{40})$/.exec(p.get('before') || '');
      if (!match || !Number.isSafeInteger(Number(match[1]))) fail('이력 위치를 확인해 주세요.');
      before = [Number(match[1]), match[2]];
    }
    // Keep every published snapshot, but omit CSS/server-only and other-chapter
    // releases from this chapter's list. A revert remains a new visible event.
    // Each row keeps the file name of its edition; one row per edition is read.
    const pages = await names(pageParam);
    const rows = (await db.prepare(`${EDITIONS}, versions AS (
      SELECT v.page,v.content_hash,v.title,v.summary,v.feedback_json,r.source_commit,r.revision,r.sequence,r.published_at,r.edition_number,
      LAG(v.content_hash) OVER (ORDER BY r.sequence,r.source_commit) AS previous_hash
      FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY source_commit ORDER BY page<>?, page) AS pick FROM content_page_versions WHERE page IN (${marks(pages)})) v
      JOIN editions r USING(source_commit) WHERE v.pick=1
    ) SELECT * FROM versions WHERE (previous_hash IS NULL OR previous_hash<>content_hash)
      AND (sequence<? OR (sequence=? AND source_commit<?)) ORDER BY sequence DESC,source_commit DESC LIMIT 21`)
      .bind(pageParam, ...pages, before[0], before[0], before[1]).all<VersionQueryRow>()).results;
    const versions = rows.slice(0, 20).map(({ feedback_json, ...row }) => ({ ...row, feedback: JSON.parse(feedback_json) as FeedbackRef[] }));
    const last = versions.at(-1);
    const viewedCommit = p.has('revision')
      ? (await db.prepare('SELECT source_commit FROM content_releases WHERE revision=? ORDER BY sequence DESC,source_commit DESC LIMIT 1').bind(p.get('revision')).first<{ source_commit: string }>())?.source_commit || ''
      : p.get('at') || book.source_commit || '';
    const numbers = (await db.prepare(EDITIONS + ' SELECT source_commit,edition_number FROM editions WHERE source_commit IN (?,?)')
      .bind(book.source_commit || '', viewedCommit).all<{ source_commit: string; edition_number: number }>()).results;
    const latest = numbers.find(v => v.source_commit === book.source_commit)?.edition_number || null;
    const viewed = numbers.find(v => v.source_commit === viewedCommit)?.edition_number;
    if (p.has('at') && !viewed) fail('게시된 판을 찾을 수 없습니다.', 404);
    return Response.json({
      ready: true,
      page: pageParam,
      current_source_commit: book.source_commit || null,
      edition: { number: viewed || null, latest, is_latest: !!viewed && viewed === latest },
      versions,
      next: rows.length > 20 && last ? last.sequence + ':' + last.source_commit : null,
    });
  }
  if (path === '/api/content/original') {
    const p = params(request, ['page', 'revision']);
    const pageParam = p.get('page') || '';
    if (!REVISION.test(p.get('revision') || '')) fail('판을 확인해 주세요.');
    const row = await db.prepare('SELECT source_commit FROM content_releases WHERE revision=? ORDER BY sequence DESC LIMIT 1').bind(p.get('revision')).first<{ source_commit: string }>();
    // Archived URLs use the file name that edition published.
    const pages = await names(pageParam);
    const stored = row && pages.length > 1
      ? await db.prepare(`SELECT page FROM content_page_versions WHERE source_commit=? AND page IN (${marks(pages)}) ORDER BY page<>?, page LIMIT 1`).bind(row.source_commit, ...pages, pageParam).first<{ page: string }>()
      : null;
    return Response.json({ url: row ? '/editions/' + row.source_commit + '/course/' + (stored?.page || pageParam) : null });
  }
  const p = params(request, ['page', 'version']);
  const edition = await loadEdition(env, p.get('version') || '');
  const article = (await names(p.get('page') || '')).map(page => articleOf(edition.assets['/course/' + page])).find(Boolean);
  if (!article) fail('이 판에는 해당 장이 없습니다.', 404);
  return Response.json({ source_commit: edition.source_commit, revision: edition.revision, published_at: edition.published_at, article });
}
