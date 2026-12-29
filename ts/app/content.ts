import type { D1Database, R2Bucket } from '../types/ambient.d.ts';
import { historyStatements, validEditionNotes, type ActiveBook, type EditionData, type ReleaseMetadata } from './content-history.ts';

export interface ContentEnv {
  DB?: D1Database;
  BUCKET?: R2Bucket;
  BOOK_PUBLISH_TOKEN?: string;
}

let cached: { key: string; bucket: R2Bucket; book: ActiveBook } | null | undefined;

async function sameSecret(a: string | undefined, b: string | undefined): Promise<boolean> {
  if (!a || !b || b.length > 200) return false;
  const [x, y] = await Promise.all([a, b].map(s => crypto.subtle.digest('SHA-256', new TextEncoder().encode(s))));
  const p = new Uint8Array(x), q = new Uint8Array(y);
  let difference = 0;
  for (let i = 0; i < p.length; i++) difference |= p[i] ^ q[i];
  return difference === 0;
}

export async function activeContent(env: ContentEnv, fallback: ActiveBook): Promise<ActiveBook> {
  if (!env.DB || !env.BUCKET) return fallback;
  const row = await env.DB.prepare("SELECT * FROM content_state WHERE id='current'").first<ReleaseMetadata>();
  if (!row) return fallback;
  if (cached?.key === row.object_key && cached.bucket === env.BUCKET) return cached.book;
  const object = await env.BUCKET.get(row.object_key);
  if (!object) throw Error('Published content object missing');
  const data = await object.json<EditionData>();
  const book: ActiveBook = {
    ...fallback,
    assets: { ...fallback.assets, ...data.assets },
    revision: data.revision,
    pages: data.pages,
    source_commit: data.source_commit,
    published_at: row.published_at,
  };
  cached = { key: row.object_key, bucket: env.BUCKET, book };
  return book;
}

export async function publishContent(request: Request, env: ContentEnv): Promise<Response> {
  if (!env.DB || !env.BUCKET || !env.BOOK_PUBLISH_TOKEN) {
    return Response.json({ error: 'Content publishing is not configured' }, { status: 503 });
  }
  if (!(await sameSecret(env.BOOK_PUBLISH_TOKEN, request.headers.get('Authorization')?.replace(/^Bearer /, '')))) {
    return Response.json({ error: 'Forbidden' }, { status: 403 });
  }
  const stream = request.body?.getReader();
  if (!stream) return new Response('Body required', { status: 400 });
  let size = 0;
  const chunks: Uint8Array[] = [];
  while (true) {
    const { value, done } = await stream.read();
    if (done) break;
    size += value.length;
    if (size > 12 * 1024 * 1024) {
      await stream.cancel();
      return new Response('Too large', { status: 413 });
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const c of chunks) { bytes.set(c, offset); offset += c.length; }
  let data: EditionData;
  try {
    data = JSON.parse(new TextDecoder().decode(bytes)) as EditionData;
  } catch {
    return new Response('Invalid JSON', { status: 400 });
  }
  if (!validEditionNotes(data.notes)) return new Response('Invalid edition notes', { status: 400 });
  if (!/^[a-f0-9]{40}$/.test(data.source_commit || '') || !/^[a-f0-9]{64}$/.test(data.revision || '') || !Number.isSafeInteger(data.sequence) || data.sequence < 1 || !Array.isArray(data.pages) || !data.pages.length || data.pages.length > 80 || data.pages.some(p => !/^[\w-]+\.html$/.test(p)) || !data.assets || Object.keys(data.assets).length > 200 || Object.entries(data.assets).some(([key, value]) => !/^\/course\/[\w./-]+$/.test(key) || key.includes('..') || typeof value !== 'string') || !data.assets['/course/index.html'] || data.pages.some(p => !data.assets['/course/' + p]?.includes(data.revision))) {
    return new Response('Invalid textbook release', { status: 400 });
  }
  const existing = await env.DB.prepare("SELECT * FROM content_state WHERE id='current'").first<ReleaseMetadata>();
  if (existing && existing.sequence > data.sequence) return Response.json({ error: 'A newer commit is already published' }, { status: 409 });
  const key = 'releases/' + data.source_commit + '-' + data.revision + '.json';
  const known = await env.DB.prepare('SELECT object_key FROM content_releases WHERE source_commit=?').bind(data.source_commit).first<{ object_key: string }>();
  if ((known && known.object_key !== key) || (existing?.source_commit === data.source_commit && existing.object_key !== key)) {
    return Response.json({ error: 'Published editions are immutable; use a new source commit' }, { status: 409 });
  }
  const saved = await env.BUCKET.get(key);
  if (saved && (await saved.text()) !== new TextDecoder().decode(bytes)) {
    return Response.json({ error: 'Published editions are immutable; use a new source commit' }, { status: 409 });
  }
  // On the first history-aware publication, retain the previously live edition
  // as the baseline. Old Git commits are not fabricated as published editions.
  if (existing && !(await env.DB.prepare('SELECT source_commit FROM content_releases WHERE source_commit=?').bind(existing.source_commit).first())) {
    const previous = await env.BUCKET.get(existing.object_key);
    if (!previous) throw Error('Previous published content missing');
    await env.DB.batch(await historyStatements(env.DB, await previous.json<EditionData>(), existing));
  }
  if (!saved) {
    const created = await env.BUCKET.put(key, bytes, { onlyIf: { etagDoesNotMatch: '*' }, httpMetadata: { contentType: 'application/json' } });
    if (!created) {
      const checkObj = await env.BUCKET.get(key);
      if (!checkObj || (await checkObj.text()) !== new TextDecoder().decode(bytes)) {
        return Response.json({ error: 'Published editions are immutable; use a new source commit' }, { status: 409 });
      }
    }
  }
  const published_at = new Date().toISOString();
  const metadata: ReleaseMetadata = { ...data, object_key: key, published_at };
  const [result] = await env.DB.batch([
    env.DB.prepare("INSERT INTO content_state(id,object_key,source_commit,revision,sequence,published_at) VALUES('current',?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET object_key=excluded.object_key,source_commit=excluded.source_commit,revision=excluded.revision,sequence=excluded.sequence,published_at=excluded.published_at WHERE content_state.sequence<=excluded.sequence").bind(key, data.source_commit, data.revision, data.sequence, published_at),
    ...(await historyStatements(env.DB, data, metadata, true)),
  ]);
  if (!result.meta.changes) return Response.json({ error: 'A newer commit is already published' }, { status: 409 });
  cached = null;
  return Response.json({ ok: true, source_commit: data.source_commit, revision: data.revision });
}
