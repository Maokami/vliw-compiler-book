import { createRemoteJWKSet, jwtVerify } from 'jose';
const keysets = new Map();
export function authReady(env) {
  return [env.MS_TENANT_ID, env.MS_CLIENT_ID, env.MS_API_AUDIENCE].every(v =>
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(v || '')) &&
    env.MS_API_SCOPE === `api://${env.MS_API_AUDIENCE}/access_as_user`;
}
export async function authenticate(request, env, localKeys) {
  if (!authReady(env)) throw new Response('회사 로그인 설정을 준비하고 있습니다.', { status: 503 });
  const token = request.headers.get('Authorization')?.match(/^Bearer (\S+)$/)?.[1];
  if (!token) throw new Response('Microsoft 로그인이 필요합니다.', { status: 401 });
  const issuer = `https://login.microsoftonline.com/${env.MS_TENANT_ID}/v2.0`;
  const url = `https://login.microsoftonline.com/${env.MS_TENANT_ID}/discovery/v2.0/keys`;
  if (!keysets.has(url)) keysets.set(url, createRemoteJWKSet(new URL(url)));
  let payload;
  try {
    ({ payload } = await jwtVerify(token, localKeys || keysets.get(url), {
      issuer, audience: env.MS_API_AUDIENCE, algorithms: ['RS256'], requiredClaims: ['exp', 'iat', 'oid', 'tid', 'scp', 'azp']
    }));
  } catch { throw new Response('로그인 세션을 다시 확인해 주세요.', { status: 401 }); }
  if (payload.tid !== env.MS_TENANT_ID || payload.azp !== env.MS_CLIENT_ID ||
      !payload.scp.split(' ').includes('access_as_user')) throw new Response('회사 접근 권한이 없습니다.', { status: 403 });
  const id = `${payload.tid}:${payload.oid}`;
  return { id, name: String(payload.name || '팀원').slice(0, 100),
    reviewer: (env.REVIEWER_IDS || '').split(',').map(s => s.trim()).includes(payload.oid) };
}
