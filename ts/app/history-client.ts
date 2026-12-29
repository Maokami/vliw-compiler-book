import { diffBlocks } from './history-diff.ts';

interface HistoryVersion {
  page?: string;
  content_hash: string;
  title: string;
  summary: string;
  source_commit: string;
  revision: string;
  sequence: number;
  published_at: string;
  edition_number: number;
  previous_hash: string | null;
  feedback?: Array<{ id: string; page: string }>;
}

interface HistoryResponse {
  ready: boolean;
  page?: string;
  current_source_commit?: string | null;
  edition?: { number: number | null; latest: number | null; is_latest: boolean };
  versions: HistoryVersion[];
  next?: string | null;
}

interface VersionArticleResponse {
  source_commit: string;
  revision: string;
  published_at: string;
  article: string;
}

const node = <K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string): HTMLElementTagNameMap[K] => {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
const date = (value: string): string => new Intl.DateTimeFormat('ko-KR', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value));
function action(text: string, run: () => void): HTMLButtonElement {
  const b = node('button', text);
  b.type = 'button';
  b.addEventListener('click', run);
  return b;
}
async function get<T>(path: string): Promise<T> {
  const r = await fetch(path, { cache: 'no-store' });
  const data = (await r.json()) as T & { error?: string };
  if (!r.ok) throw Error(data.error || '변경 이력을 불러오지 못했습니다.');
  return data;
}

export function textBlocks(html: string): string[] {
  const doc = new DOMParser().parseFromString(html, 'text/html');
  doc.querySelectorAll('script,style,.widget').forEach(n => n.remove());
  const selector = 'h1,h2,h3,h4,p,li,pre,table,figcaption,summary';
  return [...doc.querySelectorAll(selector)].filter(n => !n.parentElement?.closest(selector))
    .map(n => n.tagName === 'PRE' ? (n.textContent || '').replace(/\r\n/g, '\n').trimEnd() : n.tagName === 'TABLE'
      ? [...n.querySelectorAll('tr')].map(row => [...row.querySelectorAll('th,td')].map(cell => (cell.textContent || '').replace(/\s+/g, ' ').trim()).join(' | ')).join('\n')
      : (n.textContent || '').replace(/\s+/g, ' ').trim()).filter(Boolean);
}

export async function initHistory(article: HTMLElement): Promise<void> {
  const page = location.pathname.split('/').at(-1) || 'index.html';
  if (!/^[\w-]+\.html$/.test(page)) return;
  const edition = document.querySelector<HTMLMetaElement>('meta[name="book-edition"]')?.content;
  const revision = document.querySelector<HTMLMetaElement>('meta[name="book-revision"]')?.content;
  const versionBadge = node('strong', '판 확인 중', 'book-history-version');
  versionBadge.setAttribute('aria-live', 'polite');
  const bar = node('div', undefined, 'book-history-bar'), updated = node('small', edition ? '이전 판 · 읽기 전용' : '');
  const dialog = node('dialog', undefined, 'book-history-dialog');
  dialog.setAttribute('aria-label', '교재 변경 이력');
  const header = node('header'), title = node('h2', '이 장의 변경 이력'), close = action('닫기', () => dialog.close());
  header.append(title, close);
  const message = node('p', '', 'book-history-message');
  message.setAttribute('role', 'status');
  const list = node('ol', undefined, 'book-history-list'), comparison = node('section', undefined, 'book-history-comparison');
  let loaded = false, loading = false, next: string | null | undefined = null, current: string | null | undefined, latestHash: string | undefined;
  const more = action('이전 이력 더 보기', () => { void load(next); });
  more.hidden = true;
  const explanation = node('p', '번호는 교재 전체의 개정 순서이며, 이 장이 바뀐 판만 목록에 표시합니다. 이력 수집 전 모든 Git 커밋을 게시본으로 표시하지는 않습니다.', 'book-history-explanation');
  dialog.append(header, explanation, message, list, more, comparison);
  const open = action('변경 이력', () => { dialog.showModal(); if (!loaded) void load(); });
  bar.append(versionBadge, updated, open);
  if (edition) {
    const time = document.querySelector<HTMLMetaElement>('meta[name="book-edition-time"]')?.content;
    if (time) updated.textContent = date(time) + ' 게시본 · 읽기 전용';
    const latest = node('a', '현재 판으로');
    latest.href = '/course/' + page + location.hash;
    bar.append(latest);
  }
  article.querySelector('h1')?.after(bar);
  document.body.append(dialog);

  async function compare(version: HistoryVersion): Promise<void> {
    message.textContent = '변경 내용을 불러오는 중입니다.';
    comparison.replaceChildren();
    try {
      const query = '/api/content/version?page=' + encodeURIComponent(page) + '&version=';
      const [old, now] = await Promise.all([
        get<VersionArticleResponse>(query + version.source_commit),
        get<VersionArticleResponse>(query + (current || '')),
      ]);
      const before = textBlocks(old.article), after = textBlocks(now.article), diff = diffBlocks(before, after);
      comparison.append(node('h3', '현재 판과 비교'), node('p', '이전: ' + date(old.published_at) + ' / 현재: ' + date(now.published_at)));
      if (diff) {
        const changed = diff.filter(v => v.kind !== 'same');
        message.textContent = changed.length
          ? '바뀐 문단 ' + changed.length + '개를 표시합니다. 그림의 모양과 위젯 동작은 각 판에서 확인할 수 있습니다.'
          : '비교할 문장 차이가 없습니다. 그림·구조 변경은 각 판에서 확인할 수 있습니다.';
        for (let i = 0; i < diff.length; i++) {
          const part = diff[i];
          // A little unchanged context keeps an edit understandable without
          // forcing readers to scroll through every unchanged paragraph.
          if (part.kind === 'same' && ![diff[i - 1]?.kind, diff[i + 1]?.kind].some(k => k && k !== 'same')) continue;
          const row = node('div', undefined, 'book-history-diff ' + part.kind);
          row.append(node('strong', ({ removed: '삭제', added: '추가', same: '문맥' } as const)[part.kind]), node('p', part.text));
          comparison.append(row);
        }
      } else {
        message.textContent = '긴 장이므로 두 판의 전체 문장을 나란히 표시합니다.';
        const columns = node('div', undefined, 'book-history-columns');
        for (const [label, blocks] of [['이전 내용', before], ['현재 내용', after]] as const) {
          const section = node('section');
          section.append(node('h4', label));
          blocks.forEach(t => section.append(node('p', t)));
          columns.append(section);
        }
        comparison.append(columns);
      }
      comparison.scrollIntoView({ block: 'start' });
    } catch (error) {
      message.textContent = (error as Error).message;
    }
  }

  async function load(cursor?: string | null): Promise<void> {
    if (loading) return;
    loading = true;
    more.disabled = true;
    message.textContent = '변경 이력을 불러오는 중입니다.';
    try {
      const data = await get<HistoryResponse>('/api/content/history?page=' + encodeURIComponent(page) + (edition ? '&at=' + edition : revision ? '&revision=' + revision : '') + (cursor ? '&before=' + encodeURIComponent(cursor) : ''));
      const number = data.edition?.number, latest = data.edition?.latest;
      versionBadge.textContent = !number ? '판 정보 없음' : !edition && data.edition?.is_latest ? 'v' + number + ' · 최신판'
        : edition && data.edition?.is_latest ? 'v' + number + ' · 최신 본문의 보관본' : 'v' + number + ' · 이전 판 (최신 v' + latest + ')';
      versionBadge.classList.toggle('book-history-old', !!number && !data.edition?.is_latest);
      if (number && !data.edition?.is_latest && !bar.querySelector('a')) {
        const latestLink = node('a', '최신판으로');
        latestLink.href = '/course/' + page + location.hash;
        bar.append(latestLink);
      }
      loaded = true;
      current = data.current_source_commit;
      if (!cursor) latestHash = data.versions[0]?.content_hash;
      for (const version of data.versions) {
        const row = node('li'), stamp = node('strong', 'v' + version.edition_number + ' · ' + date(version.published_at)), links = node('div');
        // An edition from before a chapter rename is archived under its old file name.
        const read = node('a', '이 판 읽기');
        read.href = '/editions/' + version.source_commit + '/course/' + (version.page || page);
        const compareButton = action('현재 판과 비교', () => { void compare(version); });
        compareButton.disabled = !current || version.content_hash === latestHash;
        links.append(read, compareButton);
        const source = node('small', version.source_commit.slice(0, 8));
        source.title = '교재 소스 커밋';
        row.append(stamp, source, node('p', version.summary || (version.previous_hash ? '본문 개정' : '이력 수집 기준판'), 'book-history-summary'));
        for (const feedback of version.feedback || []) {
          const link = node('a', '관련 독자 의견');
          link.href = '/course/' + feedback.page + '?note=' + feedback.id;
          links.append(link);
        }
        row.append(links);
        list.append(row);
      }
      next = data.next;
      more.hidden = !next;
      message.textContent = list.children.length ? '' : '아직 기록된 게시본이 없습니다. 다음 본문 게시부터 이력이 쌓입니다.';
      if (!edition && data.versions[0] && !cursor) {
        updated.textContent = (data.versions[0].previous_hash ? '최근 본문 수정 · ' : '기준판 기록 · ') + date(data.versions[0].published_at);
      }
    } catch (error) {
      message.textContent = (error as Error).message;
      if (!loaded) versionBadge.textContent = '판 정보 확인 불가';
    } finally {
      loading = false;
      more.disabled = false;
    }
  }
  // Fetch only metadata to show the date; version contents load on demand.
  await load();
}
