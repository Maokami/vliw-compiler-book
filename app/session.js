export async function hashToken(token) {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(token)))).map(n => n.toString(16).padStart(2, '0')).join('');
}
export function cookieName(request) { return new URL(request.url).protocol === 'https:' ? '__Host-book-reader' : 'book-reader'; }
export function cookie(request, token, age = 2592000) {
  return `${cookieName(request)}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${age}${new URL(request.url).protocol === 'https:' ? '; Secure' : ''}`;
}
export async function reader(request, db) {
  const name = cookieName(request);
  const token = request.headers.get('Cookie')?.split(';').map(s => s.trim()).find(s => s.startsWith(name + '='))?.slice(name.length + 1);
  if (!token || !/^[0-9a-f]{64}$/.test(token)) return null;
  return db.prepare('SELECT id,name FROM sessions WHERE token_hash=? AND expires_at>?').bind(await hashToken(token), Math.floor(Date.now() / 1000)).first();
}
export async function createReader(request, db, name) {
  const token = Array.from(crypto.getRandomValues(new Uint8Array(32))).map(n => n.toString(16).padStart(2, '0')).join('');
  const user = { id: crypto.randomUUID(), name };
  await db.prepare('INSERT INTO sessions(token_hash,id,name,expires_at) VALUES(?,?,?,?)').bind(await hashToken(token), user.id, name, Math.floor(Date.now() / 1000) + 2592000).run();
  return { user, cookie: cookie(request, token) };
}
