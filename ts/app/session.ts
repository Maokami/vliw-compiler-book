import type { D1Database } from '../types/ambient.d.ts';

export interface ReaderUser {
  id: string;
  name: string;
  github?: { id: string; login: string };
  authorIds?: string[];
}

interface SessionQueryRow {
  id: string;
  name: string;
  github_id: string | null;
  login: string | null;
  account_name: string | null;
  account_author_id: string | null;
  linked_account: string | null;
}

const lifetime = 2592000;

export async function hashToken(token: string): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token)))).map(n => n.toString(16).padStart(2, '0')).join('');
}

export function randomToken(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(32))).map(n => n.toString(16).padStart(2, '0')).join('');
}

export function cookieName(request: Request): string {
  return new URL(request.url).protocol === 'https:' ? '__Host-book-reader' : 'book-reader';
}

export function readCookie(request: Request, name: string): string | undefined {
  return request.headers.get('Cookie')?.split(';').map(s => s.trim()).find(s => s.startsWith(name + '='))?.slice(name.length + 1);
}

export function cookie(request: Request, token: string, age: number = lifetime): string {
  return `${cookieName(request)}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${age}${new URL(request.url).protocol === 'https:' ? '; Secure' : ''}`;
}

export async function sessionHash(request: Request): Promise<string | null> {
  const token = readCookie(request, cookieName(request));
  return token && /^[0-9a-f]{64}$/.test(token) ? hashToken(token) : null;
}

export async function reader(request: Request, db: D1Database): Promise<ReaderUser | null> {
  const hash = await sessionHash(request);
  if (!hash) return null;
  const row = await db.prepare('SELECT sessions.id,sessions.name,sessions.github_id,github_accounts.login,github_accounts.name AS account_name,github_accounts.author_id AS account_author_id,github_authors.github_id AS linked_account FROM sessions LEFT JOIN github_accounts ON github_accounts.github_id=sessions.github_id LEFT JOIN github_authors ON github_authors.author_id=sessions.id WHERE token_hash=? AND expires_at>?').bind(hash, Math.floor(Date.now() / 1000)).first<SessionQueryRow>();
  if (!row) return null;
  if (!row.github_id) return row.linked_account ? null : { id: row.id, name: row.name };
  if (!row.login || row.id !== row.account_author_id) return null;
  const authors = (await db.prepare('SELECT author_id FROM github_authors WHERE github_id=?').bind(row.github_id).all<{ author_id: string }>()).results;
  return { id: row.id, name: row.account_name || row.name, github: { id: row.github_id, login: row.login }, authorIds: authors.map(a => a.author_id) };
}

export function owns(user: ReaderUser, authorId: string): boolean {
  return user.id === authorId || !!user.authorIds?.includes(authorId);
}

export async function createReader(request: Request, db: D1Database, name: string): Promise<{ user: ReaderUser; cookie: string }> {
  const token = randomToken(), user: ReaderUser = { id: crypto.randomUUID(), name };
  await db.prepare('INSERT INTO sessions(token_hash,id,name,expires_at) VALUES(?,?,?,?)').bind(await hashToken(token), user.id, name, Math.floor(Date.now() / 1000) + lifetime).run();
  return { user, cookie: cookie(request, token) };
}

export async function renameReader(db: D1Database, user: ReaderUser, name: string): Promise<ReaderUser> {
  const ids = user.github ? 'SELECT author_id FROM github_authors WHERE github_id=?' : 'SELECT ?';
  const owner = user.github?.id || user.id;
  await db.batch([
    ...(user.github ? [db.prepare('UPDATE github_accounts SET name=? WHERE github_id=?').bind(name, owner)] : []),
    db.prepare(`UPDATE sessions SET name=? WHERE ${user.github ? 'github_id' : 'id'}=?`).bind(name, owner),
    db.prepare(`UPDATE threads SET author_name=? WHERE author_id IN (${ids})`).bind(name, owner),
    db.prepare(`UPDATE replies SET author_name=? WHERE author_id IN (${ids})`).bind(name, owner),
  ]);
  return { ...user, name };
}

export async function revokeReader(request: Request, db: D1Database, all: boolean = false): Promise<void> {
  const user = all ? await reader(request, db) : null;
  if (user?.github) await db.prepare('DELETE FROM sessions WHERE github_id=?').bind(user.github.id).run();
  else {
    const hash = await sessionHash(request);
    if (hash) await db.prepare('DELETE FROM sessions WHERE token_hash=?').bind(hash).run();
  }
}
