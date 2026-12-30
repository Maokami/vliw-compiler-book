import { locate, quote, type TextAnchor } from './anchors.ts';
import { authorHue, rangeAt, sectionFor } from './note-view.ts';
import { initHistory } from './history-client.ts';
import type { ReaderUser } from './session.ts';

interface ThreadReply {
  id: string;
  thread_id: string;
  body: string;
  author_id: string;
  author_name: string;
  author_github_login?: string | null;
  created_at: string;
  updated_at?: string | null;
  deleted_at?: string | null;
}

interface ThreadItem {
  id: string;
  page: string;
  revision: string;
  anchor: TextAnchor;
  kind: 'comment' | 'proposal';
  body: string;
  replacement?: string | null;
  author_id: string;
  author_name: string;
  author_github_login?: string | null;
  created_at: string;
  updated_at?: string | null;
  deleted_at?: string | null;
  replies: ThreadReply[];
}

interface CollabConfig {
  revision: string;
  commentsReady: boolean;
  githubReady: boolean;
  mode: string;
}

interface MarkerButton extends HTMLButtonElement {
  _block: HTMLElement;
}

const articleEl = document.querySelector<HTMLElement>('article');
if (articleEl) {
  initHistory(articleEl).catch((error: Error) => console.warn('History unavailable:', error.message));
  if (!document.querySelector('meta[name="book-edition"]')) {
    start(articleEl).catch((error: Error) => console.warn('Notes unavailable:', error.message));
  }
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string): HTMLElementTagNameMap[K] {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function button(text: string, action: () => void, cls?: string): HTMLButtonElement {
  const n = el('button', text, cls);
  n.type = 'button';
  n.addEventListener('click', action);
  return n;
}
function avatar(name: string | undefined, id: string): HTMLSpanElement {
  const n = el('span', Array.from(name || '?')[0], 'note-avatar');
  n.style.setProperty('--hue', authorHue(id));
  n.setAttribute('aria-hidden', 'true');
  return n;
}

async function start(article: HTMLElement): Promise<void> {
  const rawPage = location.pathname.split('/course/')[1]?.split('/').at(-1) || 'index.html';
  const page = rawPage.includes('.') ? rawPage : rawPage + '.html';
  const config = (await fetch('/api/config').then(r => r.json())) as CollabConfig;
  const revision = document.querySelector<HTMLMetaElement>('meta[name="book-revision"]')?.content;
  let user: ReaderUser | null = null;
  let threads: ThreadItem[] = [];
  let selected: TextAnchor | undefined;
  let activeBlock: HTMLElement | null = null;
  let view: 'list' | 'compose' | 'edit' = 'list';
  let draftKind: 'comment' | 'proposal' | '' = '';
  let blocks: HTMLElement[] = [];
  let markers: MarkerButton[] = [];
  let blockThreads = new Map<HTMLElement, ThreadItem[]>();
  let paintQueued = false;
  let hoverTimer: ReturnType<typeof setTimeout> | undefined;
  const marked = new Map<string, Range>();
  const highlightNames = new Set<string>();
  const compactReader = matchMedia('(max-width: 700px)');
  const dock = button('메모 · 제안', () => { activeBlock = null; listing(); open(); }, 'book-collab-toggle');
  const panel = el('aside', undefined, 'book-collab-panel');
  panel.hidden = true;
  panel.setAttribute('aria-label', '메모와 수정 제안');
  const header = el('header'), heading = el('strong', '함께 읽기'), close = button('닫기', () => { panel.hidden = true; dock.focus(); });
  header.append(heading, close);
  const auth = el('div', undefined, 'book-collab-auth'), status = el('p', '', 'book-collab-status'), content = el('div', undefined, 'book-collab-body');
  status.setAttribute('role', 'status');
  panel.append(header, auth, status, content);
  const toolbar = el('div', undefined, 'book-collab-selection');
  toolbar.hidden = true;
  toolbar.setAttribute('role', 'toolbar');
  toolbar.setAttribute('aria-label', '선택 문장 작업');
  const viewNotes = button('문단 메모 보기', () => { listing(); open(); });
  viewNotes.hidden = true;
  toolbar.append(viewNotes, button('메모 남기기', () => compose('comment')), button('수정 제안', () => compose('proposal')));
  let pointerStartedInToolbar = true;
  document.addEventListener('pointerdown', e => {
    const t = e.target as Node | null;
    pointerStartedInToolbar = Boolean(t && toolbar.contains(t));
  }, true);
  toolbar.addEventListener('click', e => {
    if (e.detail > 0 && !pointerStartedInToolbar) {
      e.stopImmediatePropagation();
      e.preventDefault();
    }
  }, true);
  const rail = el('div', undefined, 'note-rail'), preview = el('div', undefined, 'note-preview');
  preview.hidden = true;
  preview.setAttribute('aria-label', '이 문단의 메모');
  const highlightStyle = el('style');
  document.head.append(highlightStyle);
  document.body.append(dock, panel, toolbar, rail, preview);
  const message = (text: string): void => { status.textContent = text; };

  async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
    const r = await fetch(path, { ...options, credentials: 'same-origin', headers: options.body ? { 'Content-Type': 'application/json' } : {} });
    const d = (await r.json()) as T & { error?: string };
    if (!r.ok) throw Error(d.error || '요청을 처리하지 못했습니다.');
    return d;
  }

  function open(): void {
    preview.hidden = true;
    toolbar.hidden = true;
    panel.hidden = false;
    authUI();
  }

  function githubBadge(login: string): HTMLAnchorElement {
    const badge = el('a', '@' + login + ' · GitHub 인증', 'note-github');
    badge.href = 'https://github.com/' + encodeURIComponent(login);
    badge.target = '_blank';
    badge.rel = 'noopener noreferrer';
    badge.title = '이 GitHub 계정으로 로그인했습니다. 표시 이름은 자유롭게 정합니다.';
    return badge;
  }

  function githubButton(): void {
    if (!config.githubReady || user?.github) return;
    const login = button(user ? 'GitHub 계정 연결' : 'GitHub으로 로그인', () => {
      void (async () => {
        login.disabled = true;
        try {
          const result = await api<{ url: string }>('/api/auth/github', {
            method: 'POST',
            body: JSON.stringify({ returnTo: location.pathname + location.search + location.hash }),
          });
          location.assign(result.url);
        } catch (error) {
          message((error as Error).message);
          login.disabled = false;
        }
      })();
    }, 'note-github-login');
    auth.append(
      el('small', user
        ? 'GitHub 사용자명이 메모에 공개됩니다. 연결하면 이 브라우저의 기존 메모·답글·수정 제안도 GitHub 계정과 공개적으로 연결됩니다. 이름만으로 계속 참여할 수도 있습니다.'
        : 'GitHub으로 참여하면 메모에 GitHub 사용자명이 공개됩니다. 이름만 설정해도 참여할 수 있습니다.'),
      login
    );
  }

  async function logout(all: boolean = false): Promise<void> {
    if (all && !confirm('모든 기기에서 이 GitHub 계정의 교재 로그인을 해제할까요?')) return;
    try {
      await api('/api/session' + (all ? '?all=1' : ''), { method: 'DELETE' });
      user = null;
      authUI();
      view = 'list';
      await refresh();
      message('로그아웃했습니다. 글은 그대로 남아 있습니다.');
    } catch (error) {
      message((error as Error).message);
    }
  }

  function authUI(editMode: boolean = false): void {
    auth.replaceChildren();
    if (user && !editMode) {
      auth.append(avatar(user.name, user.id), el('span', user.name), button('이름 변경', () => authUI(true), 'note-quiet'));
      if (user.github) {
        auth.append(githubBadge(user.github.login), button('로그아웃', () => { void logout(); }, 'note-quiet'), button('모든 기기에서 로그아웃', () => { void logout(true); }, 'note-quiet'));
      } else {
        auth.append(el('small', '로그인 없이 참여 중입니다. 표시 이름은 본인 인증을 거치지 않습니다.'));
        githubButton();
      }
      return;
    }
    const form = el('form'), input = el('input');
    input.placeholder = '표시할 이름';
    input.setAttribute('aria-label', '표시할 이름');
    input.required = true;
    input.maxLength = 40;
    input.value = user?.name || '';
    const submit = el('button', user ? '변경' : '이름 설정');
    submit.type = 'submit';
    submit.disabled = !config.commentsReady;
    form.append(input, submit);
    if (user) form.append(button('취소', () => authUI()));
    auth.append(form, el('small', user?.github ? '표시 이름은 자유롭게 정합니다. 연결된 GitHub 계정은 바뀌지 않습니다.' : '로그인 없이 참여합니다. 메모는 공개되며 이름은 본인 인증을 거치지 않습니다.'));
    if (!user) githubButton();
    form.addEventListener('submit', e => {
      e.preventDefault();
      void (async () => {
        submit.disabled = true;
        try {
          user = await api<ReaderUser>('/api/session', { method: 'POST', body: JSON.stringify({ name: input.value }) });
          authUI();
          if (view === 'compose' && draftKind) compose(draftKind);
          else await refresh();
        } catch (error) {
          message((error as Error).message);
        } finally {
          submit.disabled = false;
        }
      })();
    });
  }

  function blockFor(node: Node | EventTarget | null): HTMLElement | null {
    const target = node as Node | null;
    const element = target?.nodeType === 1 ? (target as Element) : target?.parentElement;
    return (element?.closest('[data-note-block]') as HTMLElement | null) || null;
  }

  function anchorFor(block: HTMLElement): TextAnchor {
    const before = document.createRange();
    before.selectNodeContents(article);
    before.setEnd(block, 0);
    const fullText = article.textContent || '';
    const start = before.toString().length, end = start + Math.min((block.textContent || '').length, 1800);
    return quote(fullText, start, end, sectionFor(article, block));
  }

  function chooseBlock(block: HTMLElement): void {
    activeBlock = block;
    selected = anchorFor(block);
  }

  function chooseSelection(): boolean {
    const s = getSelection();
    if (!s?.rangeCount || s.isCollapsed) return false;
    const r = s.getRangeAt(0);
    if (!article.contains(r.startContainer) || !article.contains(r.endContainer)) return false;
    const block = blockFor(r.startContainer);
    if (!block || !s.toString().trim()) return false;
    if (s.toString().length > 2000) {
      message('한 번에 2,000자 이내의 문장을 선택해 주세요.');
      return false;
    }
    const before = document.createRange();
    before.selectNodeContents(article);
    before.setEnd(r.startContainer, r.startOffset);
    const start = before.toString().length;
    selected = quote(article.textContent || '', start, start + s.toString().length, sectionFor(article, block));
    activeBlock = block;
    viewNotes.hidden = true;
    const rect = r.getBoundingClientRect();
    toolbar.style.left = Math.max(8, Math.min(rect.left, innerWidth - 235)) + 'px';
    toolbar.style.top = Math.max(8, Math.min(rect.bottom + 8, innerHeight - 60)) + 'px';
    return true;
  }

  document.addEventListener('selectionchange', () => {
    if (!getSelection()?.isCollapsed) {
      setTimeout(() => { if (panel.hidden && chooseSelection()) toolbar.hidden = false; }, 80);
    }
  });
  document.addEventListener('pointerup', e => {
    const target = e.target as Element | null;
    if (e.button !== 0 || !panel.hidden || (target && (toolbar.contains(target) || rail.contains(target) || preview.contains(target)))) return;
    setTimeout(() => {
      toolbar.hidden = !chooseSelection();
      if (!toolbar.hidden || !panel.hidden) return;
      const block = blockFor(target);
      if (!block) return;
      if (compactReader.matches) {
        if (target?.closest('a,button,input,label,select,summary,textarea,[role="button"],[contenteditable]')) return;
        chooseBlock(block);
        const count = blockThreads.get(block)?.length || 0;
        viewNotes.hidden = !count;
        viewNotes.textContent = '메모 ' + count + '개 보기';
        toolbar.hidden = false;
      } else if (e.pointerType === 'touch') {
        chooseBlock(block);
        for (const m of markers) m.classList.toggle('active', m._block === block);
      }
    }, 0);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      panel.hidden = true;
      toolbar.hidden = true;
      preview.hidden = true;
    }
  });

  function jump(thread: ThreadItem): void {
    const hit = locate(article.textContent || '', thread.anchor);
    if (hit.status !== 'exact' && hit.status !== 'moved') {
      message('원래 문장이 바뀌었습니다. 저장된 인용문을 참고해 주세요.');
      return;
    }
    const r = rangeAt(article, hit.start, hit.end);
    if (!r) return;
    const node = r.startContainer.parentElement;
    if (!node) return;
    for (let p: HTMLElement | null = node; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS') (p as HTMLDetailsElement).open = true;
    }
    node.scrollIntoView({ block: 'center', behavior: 'smooth' });
    activeBlock = blockFor(node);
    selected = thread.anchor;
  }

  async function refresh(): Promise<void> {
    const d = await api<{ threads: ThreadItem[] }>('/api/threads?page=' + encodeURIComponent(page));
    threads = d.threads;
    decorate();
    if (view === 'list') listing();
  }

  function authorLine(name: string, id: string, created?: string, updated?: string | null, githubLogin?: string | null): HTMLDivElement {
    const line = el('div', undefined, 'note-author');
    line.append(avatar(name, id), el('strong', name));
    if (githubLogin) line.append(githubBadge(githubLogin));
    if (created) {
      const t = el('time', new Date(created).toLocaleString('ko-KR', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) + (updated && updated !== created ? ' · 수정됨' : ''));
      t.dateTime = created;
      line.append(t);
    }
    return line;
  }

  function actions(row: ThreadItem | ThreadReply, isReply: boolean = false): HTMLDivElement {
    const bar = el('div', undefined, 'note-actions');
    if (!user || (user.id !== row.author_id && !user.authorIds?.includes(row.author_id)) || row.deleted_at) return bar;
    bar.append(
      button('수정', () => edit(row, isReply), 'note-quiet'),
      button('삭제', () => {
        void (async () => {
          if (!confirm(isReply ? '이 답글을 삭제할까요?' : '이 메모를 삭제할까요? 다른 독자의 답글은 남습니다.')) return;
          try {
            await api((isReply ? '/api/replies/' : '/api/threads/') + row.id, { method: 'DELETE' });
            await refresh();
          } catch (error) {
            message((error as Error).message);
          }
        })();
      }, 'note-quiet')
    );
    return bar;
  }

  function listing(focusId?: string): void {
    view = 'list';
    draftKind = '';
    message('');
    content.replaceChildren();
    heading.textContent = activeBlock ? '이 문단의 메모' : '전체 메모';
    const tabs = el('div', undefined, 'note-filters');
    tabs.append(
      button('전체 ' + threads.length, () => { activeBlock = null; listing(); }, !activeBlock ? 'selected' : ''),
      button('이 문단', () => {
        if (!activeBlock && selected) activeBlock = blockFor(rangeAt(article, selected.start, selected.end)?.startContainer || null);
        listing();
      }, activeBlock ? 'selected' : '')
    );
    content.append(tabs);
    if (selected) {
      const add = el('div', undefined, 'note-add');
      add.append(button('＋ 메모', () => compose('comment')), button('수정 제안', () => compose('proposal')));
      content.append(add);
    } else {
      content.append(el('p', compactReader.matches ? '본문의 문단을 탭하거나 문장을 선택하면 메모나 수정 제안을 남길 수 있습니다.' : '문장을 선택하거나 문단 옆 ＋ 버튼을 눌러 메모를 남기세요.', 'note-hint'));
    }
    const visible = activeBlock ? blockThreads.get(activeBlock) || [] : threads;
    if (!visible.length) content.append(el('p', '아직 메모가 없습니다. 첫 의견을 남겨 보세요.', 'note-empty'));
    for (const thread of visible) {
      const box = el('section', undefined, 'book-collab-thread');
      box.dataset.thread = thread.id;
      box.style.setProperty('--hue', authorHue(thread.author_id));
      box.append(authorLine(thread.author_name, thread.author_id, thread.created_at, thread.updated_at, thread.author_github_login));
      if (thread.kind === 'proposal') box.append(el('span', '수정 제안', 'note-kind'));
      const cited = button(thread.anchor.exact, () => jump(thread), 'note-quote');
      cited.title = '본문 위치 보기';
      box.append(cited);
      box.append(el('p', thread.deleted_at ? '작성자가 삭제한 메모입니다.' : thread.body, thread.deleted_at ? 'note-deleted' : 'note-text'));
      if (thread.replacement && !thread.deleted_at) box.append(el('small', '제안하는 문장', 'note-hint'), el('div', thread.replacement, 'book-collab-replacement'));
      const hit = locate(article.textContent || '', thread.anchor);
      if (hit.status !== 'exact' && hit.status !== 'moved') box.append(el('small', '이전 판의 메모 · 원래 문장이 바뀌었습니다.', 'book-collab-stale'));
      if (thread.revision !== revision) {
        box.append(button('작성 당시 판 보기', () => {
          void (async () => {
            try {
              const original = await api<{ url: string | null }>('/api/content/original?page=' + encodeURIComponent(page) + '&revision=' + encodeURIComponent(thread.revision));
              if (original.url) location.assign(original.url);
              else message('이 메모의 판은 이력 수집을 시작하기 전입니다. 메모에 남은 인용문으로 당시 문장을 확인할 수 있습니다.');
            } catch (error) {
              message((error as Error).message);
            }
          })();
        }, 'note-quiet'));
      }
      box.append(actions(thread));
      for (const reply of thread.replies) {
        const item = el('div', undefined, 'book-collab-reply');
        item.dataset.reply = reply.id;
        item.append(authorLine(reply.author_name, reply.author_id, reply.created_at, reply.updated_at, reply.author_github_login), el('p', reply.body, 'note-text'), actions(reply, true));
        box.append(item);
      }
      const form = el('form', undefined, 'note-reply-form'), input = el('textarea');
      input.placeholder = user ? '답글을 남겨 보세요' : '위에서 이름을 설정하면 답글을 남길 수 있습니다';
      input.setAttribute('aria-label', '답글');
      input.required = true;
      input.maxLength = 6000;
      input.disabled = !user;
      input.rows = 2;
      const submit = el('button', '답글 남기기');
      submit.type = 'submit';
      submit.disabled = !user;
      form.append(input, submit);
      box.append(form);
      form.addEventListener('submit', e => {
        e.preventDefault();
        void (async () => {
          submit.disabled = true;
          try {
            await api('/api/threads/' + thread.id + '/replies', { method: 'POST', body: JSON.stringify({ body: input.value }) });
            await refresh();
          } catch (error) {
            message((error as Error).message);
          } finally {
            submit.disabled = false;
          }
        })();
      });
      content.append(box);
    }
    const exportButton = button('수정 제안 내려받기', () => {
      void (async () => {
        try {
          const data = await api<unknown>('/api/proposals/export');
          const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
          const a = el('a');
          a.href = url;
          a.download = 'book-proposals.json';
          a.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
        } catch (error) {
          message((error as Error).message);
        }
      })();
    }, 'note-export');
    content.append(exportButton);
    if (focusId) requestAnimationFrame(() => content.querySelector('[data-thread="' + focusId + '"]')?.scrollIntoView({ block: 'nearest' }));
  }

  function compose(kind: 'comment' | 'proposal'): void {
    if (!selected) return;
    view = 'compose';
    draftKind = kind;
    open();
    message('');
    content.replaceChildren();
    heading.textContent = kind === 'proposal' ? '수정 제안' : '메모 남기기';
    content.append(button('‹ 메모로 돌아가기', () => listing(), 'note-quiet'), el('blockquote', selected.exact, 'note-compose-quote'));
    const anchor = structuredClone(selected), form = el('form'), input = el('textarea');
    input.maxLength = 6000;
    input.required = true;
    input.rows = 5;
    input.placeholder = kind === 'proposal' ? '수정 이유를 적어 주세요' : '의견이나 질문을 남겨 주세요';
    input.setAttribute('aria-label', kind === 'proposal' ? '수정 이유' : '메모');
    input.disabled = !user;
    const replacement = el('textarea');
    replacement.rows = 5;
    replacement.value = anchor.exact;
    replacement.required = true;
    replacement.maxLength = 6000;
    replacement.setAttribute('aria-label', '제안하는 문장');
    replacement.disabled = !user;
    if (kind === 'proposal') {
      const sentenceLabel = el('label', '제안하는 문장'), reasonLabel = el('label', '수정 이유');
      sentenceLabel.htmlFor = replacement.id = 'note-proposal-replacement';
      reasonLabel.htmlFor = input.id = 'note-proposal-reason';
      form.append(sentenceLabel, replacement, reasonLabel);
    }
    const submit = el('button', kind === 'proposal' ? '제안 남기기' : '메모 남기기');
    submit.type = 'submit';
    submit.disabled = !user;
    form.append(input, submit);
    content.append(form);
    form.addEventListener('submit', e => {
      e.preventDefault();
      if (kind === 'proposal' && replacement.value === anchor.exact) {
        message('제안하는 문장을 원문과 다르게 수정해 주세요.');
        replacement.focus();
        return;
      }
      void (async () => {
        submit.disabled = true;
        try {
          const r = await api<{ id: string }>('/api/threads', {
            method: 'POST',
            body: JSON.stringify({ page, revision, anchor, kind, body: input.value, replacement: replacement.value }),
          });
          view = 'list';
          await refresh();
          listing(r.id);
        } catch (error) {
          message((error as Error).message);
        } finally {
          submit.disabled = false;
        }
      })();
    });
    panel.scrollTop = 0;
    if (user) {
      const target = kind === 'proposal' ? replacement : input;
      target.focus();
      if (kind === 'proposal') target.select();
    }
  }

  function edit(row: ThreadItem | ThreadReply, isReply: boolean): void {
    view = 'edit';
    open();
    message('');
    content.replaceChildren();
    const threadRow = row as ThreadItem;
    const proposal = !isReply && threadRow.kind === 'proposal';
    heading.textContent = isReply ? '답글 수정' : proposal ? '제안 수정' : '메모 수정';
    content.append(button('‹ 취소', () => listing(), 'note-quiet'));
    if (proposal) content.append(el('blockquote', threadRow.anchor.exact, 'note-compose-quote'));
    const form = el('form'), input = el('textarea');
    input.value = row.body;
    input.rows = 6;
    input.maxLength = 6000;
    input.required = true;
    input.setAttribute('aria-label', proposal ? '수정 이유' : '수정할 내용');
    const replacement = el('textarea');
    replacement.value = proposal ? (threadRow.replacement || '') : '';
    replacement.rows = 5;
    replacement.maxLength = 6000;
    replacement.required = true;
    replacement.setAttribute('aria-label', '제안하는 문장');
    if (proposal) {
      const sentenceLabel = el('label', '제안하는 문장'), reasonLabel = el('label', '수정 이유');
      sentenceLabel.htmlFor = replacement.id = 'note-proposal-replacement';
      reasonLabel.htmlFor = input.id = 'note-proposal-reason';
      form.append(sentenceLabel, replacement, reasonLabel);
    }
    const submit = el('button', '수정 저장');
    submit.type = 'submit';
    form.append(input, submit);
    content.append(form);
    form.addEventListener('submit', e => {
      e.preventDefault();
      if (proposal && replacement.value === threadRow.anchor.exact) {
        message('제안하는 문장을 원문과 다르게 수정해 주세요.');
        replacement.focus();
        return;
      }
      void (async () => {
        submit.disabled = true;
        try {
          await api((isReply ? '/api/replies/' : '/api/threads/') + row.id, {
            method: 'PATCH',
            body: JSON.stringify({
              body: input.value,
              replacement: replacement.value,
              expected_updated_at: row.updated_at || row.created_at,
            }),
          });
          view = 'list';
          await refresh();
        } catch (error) {
          message((error as Error).message);
        } finally {
          submit.disabled = false;
        }
      })();
    });
    if (proposal) {
      replacement.focus();
      replacement.select();
    } else {
      input.focus();
    }
  }

  function previewFor(block: HTMLElement, marker: HTMLElement): void {
    const list = blockThreads.get(block) || [];
    if (!list.length || !panel.hidden || matchMedia('(hover: none)').matches) return;
    clearTimeout(hoverTimer);
    preview.replaceChildren();
    for (const thread of list.slice(0, 3)) {
      const card = button('', () => { chooseBlock(block); listing(thread.id); open(); }, 'note-preview-item');
      card.append(
        authorLine(thread.author_name, thread.author_id),
        el('p', thread.deleted_at ? '삭제된 메모에 답글이 남아 있습니다.' : thread.body.slice(0, 180)),
        el('small', (thread.kind === 'proposal' ? '수정 제안 · ' : '') + '답글 ' + thread.replies.length)
      );
      preview.append(card);
    }
    const r = marker.getBoundingClientRect();
    preview.style.left = Math.max(8, Math.min(r.left - 310, innerWidth - 330)) + 'px';
    preview.style.top = Math.max(8, Math.min(r.top, innerHeight - 280)) + 'px';
    preview.hidden = false;
  }

  function hidePreview(): void {
    hoverTimer = setTimeout(() => { preview.hidden = true; }, 180);
  }
  preview.addEventListener('pointerenter', () => clearTimeout(hoverTimer));
  preview.addEventListener('pointerleave', hidePreview);
  article.addEventListener('pointerover', e => {
    const b = blockFor(e.target);
    if (!b || b === blockFor(e.relatedTarget)) return;
    const m = markers.find(x => x._block === b);
    if (m) {
      markers.forEach(x => x.classList.toggle('active', x === m));
      previewFor(b, m);
    }
  });
  article.addEventListener('pointerleave', hidePreview);

  function decorate(): void {
    const text = article.textContent || '';
    marked.clear();
    blockThreads = new Map();
    for (const name of highlightNames) if (globalThis.CSS?.highlights) CSS.highlights.delete(name);
    highlightNames.clear();
    const colors = new Map<string, { hue: string; ranges: Range[] }>();
    for (const thread of threads) {
      const hit = locate(text, thread.anchor);
      if (hit.status !== 'exact' && hit.status !== 'moved') continue;
      const range = rangeAt(article, hit.start, hit.end);
      if (!range) continue;
      const block = blockFor(range.startContainer);
      if (!block) continue;
      for (const touched of blocks.filter(b => range.intersectsNode(b))) {
        if (!blockThreads.has(touched)) blockThreads.set(touched, []);
        blockThreads.get(touched)!.push(thread);
      }
      marked.set(thread.id, range);
      const hue = authorHue(thread.author_id), name = 'book-note-' + hue;
      if (!colors.has(name)) colors.set(name, { hue, ranges: [] });
      colors.get(name)!.ranges.push(range);
    }
    highlightStyle.textContent = '';
    if (globalThis.CSS?.highlights && globalThis.Highlight) {
      for (const [name, { hue, ranges }] of colors) {
        CSS.highlights.set(name, new Highlight(...ranges));
        highlightNames.add(name);
        highlightStyle.textContent += `::highlight(${name}){background-color:hsl(${hue} 75% 78% / .42);text-decoration:underline hsl(${hue} 45% 55% / .6);}`;
      }
    }
    dock.textContent = '메모 · 제안' + (threads.length ? ' ' + threads.length : '');
    position();
  }

  function indexBlocks(): void {
    blocks = Array.from(article.querySelectorAll<HTMLElement>('p,li,pre,figcaption,h2,h3,td')).filter(n =>
      !n.closest('[data-widget],[data-reservation-demo],svg,.bibliography,nav,.pager') && !n.querySelector('p,pre,li') && (n.textContent || '').trim().length >= 2
    );
    rail.replaceChildren();
    markers = blocks.map((block, i) => {
      block.dataset.noteBlock = String(i);
      const marker = button('＋', () => {
        chooseBlock(block);
        if (blockThreads.get(block)?.length) { listing(); open(); } else compose('comment');
      }, 'note-marker') as MarkerButton;
      marker._block = block;
      marker.addEventListener('pointerenter', () => previewFor(block, marker));
      marker.addEventListener('pointerleave', hidePreview);
      marker.addEventListener('focus', () => previewFor(block, marker));
      marker.addEventListener('blur', hidePreview);
      rail.append(marker);
      return marker;
    });
    decorate();
  }

  function position(): void {
    for (const marker of markers) {
      const block = marker._block, r = block.getBoundingClientRect(), list = blockThreads.get(block) || [];
      marker.hidden = r.height === 0 || r.width === 0;
      marker.style.left = Math.max(0, Math.min(r.right + 5, innerWidth - 38)) + 'px';
      marker.style.top = (scrollY + r.top + 1) + 'px';
      marker.textContent = list.length ? '▤ ' + list.length : '＋';
      marker.classList.toggle('has-notes', !!list.length);
      marker.setAttribute('aria-label', (list.length ? '메모 ' + list.length + '개 보기: ' : '이 문단에 메모 남기기: ') + (block.textContent || '').trim().slice(0, 35));
      if (list.length) marker.style.setProperty('--hue', authorHue(list[0].author_id));
    }
    rail.querySelectorAll('.note-highlight-fallback').forEach(n => n.remove());
    if (!globalThis.CSS?.highlights) {
      for (const thread of threads) {
        const range = marked.get(thread.id);
        if (!range) continue;
        for (const r of range.getClientRects()) {
          const n = el('span', undefined, 'note-highlight-fallback');
          Object.assign(n.style, {
            left: r.left + 'px',
            top: scrollY + r.top + 'px',
            width: r.width + 'px',
            height: r.height + 'px',
            background: `hsl(${authorHue(thread.author_id)} 75% 75% / .28)`,
          });
          rail.append(n);
        }
      }
    }
  }

  function queuePosition(): void {
    if (paintQueued) return;
    paintQueued = true;
    requestAnimationFrame(() => { paintQueued = false; position(); });
  }
  window.addEventListener('resize', queuePosition);
  window.addEventListener('scroll', () => { preview.hidden = true; toolbar.hidden = true; queuePosition(); }, { passive: true });
  if (globalThis.ResizeObserver) new ResizeObserver(queuePosition).observe(article);
  let mutationTimer: ReturnType<typeof setTimeout> | undefined;
  new MutationObserver(() => {
    clearTimeout(mutationTimer);
    mutationTimer = setTimeout(indexBlocks, 150);
  }).observe(article, { childList: true, subtree: true, characterData: true });
  user = await api<ReaderUser | null>('/api/me').catch(() => null);
  authUI();
  indexBlocks();
  await refresh();
  const linkedNote = new URL(location.href).searchParams.get('note');
  if (linkedNote && threads.some(t => t.id === linkedNote)) { listing(linkedNote); open(); }
  const loginResult = new URL(location.href).searchParams.get('github_login');
  if (loginResult) {
    const url = new URL(location.href);
    url.searchParams.delete('github_login');
    history.replaceState(null, '', url.pathname + url.search + url.hash);
    open();
    message(loginResult === 'ok' && user?.github
      ? 'GitHub 계정을 연결했습니다. 다른 기기에서도 같은 계정으로 글을 관리할 수 있습니다.'
      : loginResult === 'denied'
        ? 'GitHub 로그인을 취소했습니다. 이름만 설정해도 참여할 수 있습니다.'
        : 'GitHub 로그인을 완료하지 못했습니다. 다시 시도해 주세요.');
  }
  setInterval(() => {
    if (!document.hidden && view === 'list' && !content.querySelector('textarea:focus')) {
      refresh().catch(() => {});
    }
  }, 30000);
}
