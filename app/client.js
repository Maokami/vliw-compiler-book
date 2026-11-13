import { PublicClientApplication, InteractionRequiredAuthError } from '@azure/msal-browser';
import { locate, quote } from './anchors.js';

const article = document.querySelector('article');
if (article) start().catch(error => console.warn('Collaboration unavailable:', error.message));

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function button(text, action) {
  const node = el('button', text); node.type = 'button'; node.addEventListener('click', action); return node;
}
async function start() {
  const page = location.pathname.split('/course/')[1]?.split('/').at(-1) || 'index.html';
  const pageName = page.includes('.') ? page : page + '.html';
  const config = await fetch('/api/config').then(r => r.json());
  const revision = document.querySelector('meta[name="book-revision"]')?.content;
  let msal, user, selected, threads = [], busy = false, composeKind = '';
  if (config.authReady) {
    msal = new PublicClientApplication({ auth: { clientId: config.clientId,
      authority: `https://login.microsoftonline.com/${config.tenantId}`,
      redirectUri: location.origin + '/auth/redirect.html' },
      cache: { cacheLocation: 'sessionStorage' } });
    await msal.initialize();
  }
  const toggle = button('메모 · 질문', () => show()); toggle.className = 'book-collab-toggle';
  const panel = el('aside', undefined, 'book-collab-panel'); panel.hidden = true;
  panel.setAttribute('aria-label', '교재 메모와 질문');
  const header = el('header'), title = el('strong', '함께 읽기');
  header.append(title, button('닫기', () => { panel.hidden = true; toggle.focus(); }));
  const status = el('p', '', 'book-collab-status'); status.setAttribute('role', 'status');
  const authbar = el('div', undefined, 'book-collab-auth'), content = el('div', undefined, 'book-collab-body');
  panel.append(header, authbar, status, content);
  const menu = el('div', undefined, 'book-collab-selection'); menu.hidden = true;
  menu.setAttribute('role', 'toolbar'); menu.setAttribute('aria-label', '선택 문장 작업');
  for (const [kind, label] of [['comment', '메모'], ['ask', 'AI 질문'], ['proposal', '수정 제안']]) menu.append(button(label, () => compose(kind)));
  document.body.append(toggle, panel, menu);
  const message = text => { status.textContent = text; };
  async function token(interactive = false) {
    if (!msal) throw Error('회사 로그인 연결을 준비하고 있습니다.');
    const account = msal.getAllAccounts()[0];
    if (!account) {
      if (!interactive) throw Error('회사 Microsoft 계정으로 로그인해 주세요.');
      return (await msal.loginPopup({ scopes: [config.scope] })).accessToken;
    }
    try { return (await msal.acquireTokenSilent({ scopes: [config.scope], account })).accessToken; }
    catch (error) {
      if (interactive && error instanceof InteractionRequiredAuthError) return (await msal.acquireTokenPopup({ scopes: [config.scope], account })).accessToken;
      throw Error('로그인 버튼으로 Microsoft 계정을 다시 확인해 주세요.');
    }
  }
  async function api(path, options = {}) {
    const access = await token();
    const response = await fetch(path, { ...options, headers: { Authorization: 'Bearer ' + access,
      ...(options.body ? { 'Content-Type': 'application/json' } : {}) } });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || '요청을 처리하지 못했습니다.');
    return data;
  }
  function authUI() {
    authbar.replaceChildren();
    if (user) {
      authbar.append(el('span', user.name + ' · 회사 계정'), button('로그아웃', async () => {
        try { await msal.logoutPopup({ account: msal.getAllAccounts()[0], postLogoutRedirectUri: location.origin + '/auth/redirect.html' }); }
        finally { user = null; threads = []; authUI(); listing(); }
      }));
    } else {
      const login = button('Microsoft 회사 계정으로 로그인', async () => {
        if (busy) return; busy = true; login.disabled = true;
        try { await token(true); user = await api('/api/me'); authUI(); if (composeKind) compose(composeKind); else await load(); }
        catch (error) { message(error.message); }
        finally { busy = false; login.disabled = false; }
      });
      login.disabled = !config.authReady; authbar.append(login);
      authbar.append(el('p', config.authReady ? '팀 메모는 로그인한 회사 구성원에게만 보입니다.' : '회사 로그인 연결을 준비하고 있습니다. 교재는 계속 읽을 수 있습니다.'));
    }
  }
  async function load() {
    if (!user) return listing();
    try { threads = (await api('/api/threads?page=' + encodeURIComponent(pageName))).threads; listing(); }
    catch (error) { message(error.message); }
  }
  function show() { panel.hidden = false; menu.hidden = true; authUI(); load(); }
  function setSelection() {
    const selection = getSelection();
    if (!selection?.rangeCount || selection.isCollapsed) return false;
    const range = selection.getRangeAt(0);
    if (!article.contains(range.startContainer) || !article.contains(range.endContainer)) return false;
    const parent = range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement;
    if (parent.closest('[data-widget],[data-reservation-demo]')) return false;
    const before = document.createRange(); before.selectNodeContents(article); before.setEnd(range.startContainer, range.startOffset);
    const start = before.toString().length, end = start + range.toString().length;
    if (end - start < 2 || end - start > 2000 || !range.toString().trim()) return false;
    let section = '';
    for (const heading of article.querySelectorAll('h2[id]')) {
      if (heading.compareDocumentPosition(parent) & Node.DOCUMENT_POSITION_FOLLOWING || heading === parent || heading.contains(parent)) section = heading.id;
    }
    selected = quote(article.textContent, start, end, section);
    const rect = range.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(rect.left, innerWidth - 250)) + 'px';
    menu.style.top = Math.max(8, Math.min(rect.bottom + 8, innerHeight - 52)) + 'px';
    return true;
  }
  document.addEventListener('pointerup', event => {
    if (panel.contains(event.target) || menu.contains(event.target)) return;
    setTimeout(() => { menu.hidden = !setSelection(); }, 0);
  });
  // Keyboard selection has the same actions without requiring a pointer.
  document.addEventListener('keyup', event => {
    if (event.shiftKey && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) menu.hidden = !setSelection();
    if (event.key === 'Escape') { menu.hidden = true; panel.hidden = true; }
  });
  function highlight(anchor) {
    const hit = locate(article.textContent, anchor);
    if (!['exact', 'moved'].includes(hit.status)) return message('본문이 바뀌어 원래 위치를 확정할 수 없습니다. 아래 인용문을 참고해 주세요.');
    const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT);
    let node, offset = 0, first, last;
    while ((node = walker.nextNode())) {
      if (!first && hit.start < offset + node.length) first = [node, hit.start - offset];
      if (hit.end <= offset + node.length) { last = [node, hit.end - offset]; break; }
      offset += node.length;
    }
    if (!first || !last) return;
    const range = document.createRange(); range.setStart(...first); range.setEnd(...last);
    const selection = getSelection(); selection.removeAllRanges(); selection.addRange(range);
    first[0].parentElement.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
  function listing() {
    composeKind = '';
    content.replaceChildren(); message('');
    content.append(el('p', '본문에서 문장을 선택하면 메모, AI 질문, 수정 제안을 남길 수 있습니다.'));
    if (!user) return;
    if (user.reviewer) content.append(button('채택한 수정안 내려받기', async () => {
      try {
        const data = await api('/api/proposals/export'), blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob), link = el('a'); link.href = url; link.download = 'book-proposals.json'; link.click(); URL.revokeObjectURL(url);
      } catch (error) { message(error.message); }
    }));
    if (!threads.length) content.append(el('p', '이 장에 남긴 메모가 아직 없습니다.'));
    for (const thread of threads) {
      const box = el('section', undefined, 'book-collab-thread');
      const label = { open: '열림', resolved: '해결됨', accepted: '채택됨 · 본문 반영 대기', rejected: '보류됨' }[thread.status];
      box.append(el('strong', (thread.kind === 'proposal' ? '수정 제안' : '메모') + ' · ' + label),
        el('small', `${thread.author_name} · ${new Date(thread.created_at).toLocaleString('ko-KR')}`),
        el('blockquote', thread.anchor.exact), button('본문 위치 보기', () => highlight(thread.anchor)), el('p', thread.body));
      if (thread.replacement) box.append(el('div', thread.replacement, 'book-collab-replacement'));
      const hit = locate(article.textContent, thread.anchor);
      if (hit.status === 'missing' || hit.status === 'ambiguous') box.append(el('p', '이전 판의 메모 · 원래 문장 위치를 다시 확인해 주세요.', 'book-collab-stale'));
      for (const reply of thread.replies) {
        const item = el('div', undefined, 'book-collab-reply'); item.append(el('small', reply.author_name), el('p', reply.body)); box.append(item);
      }
      const form = el('form'), input = el('textarea'); input.placeholder = '답글'; input.setAttribute('aria-label', '답글'); input.maxLength = 6000; input.required = true;
      const submit = el('button', '답글 남기기'); submit.type = 'submit'; form.append(input, submit);
      form.addEventListener('submit', async event => {
        event.preventDefault(); submit.disabled = true;
        try { await api(`/api/threads/${thread.id}/replies`, { method: 'POST', body: JSON.stringify({ body: input.value }) }); await load(); }
        catch (error) { message(error.message); } finally { submit.disabled = false; }
      }); box.append(form);
      if (user.reviewer) for (const [state, text] of thread.kind === 'proposal' ? [['accepted', '채택'], ['rejected', '보류'], ['open', '다시 열기']] : [['resolved', '해결'], ['open', '다시 열기']]) {
        box.append(button(text, async () => {
          try { await api(`/api/threads/${thread.id}`, { method: 'PATCH', body: JSON.stringify({ status: state }) }); await load(); }
          catch (error) { message(error.message); }
        }));
      }
      content.append(box);
    }
  }
  function compose(kind) {
    composeKind = kind;
    panel.hidden = false; menu.hidden = true; message(''); authUI(); content.replaceChildren();
    if (!selected) { listing(); return message('먼저 본문에서 문장을 선택해 주세요.'); }
    const anchor = structuredClone(selected);
    content.append(button('이 장의 메모 보기', listing), el('h3', { comment: '메모 남기기', ask: '선택한 부분 질문하기', proposal: '수정 제안' }[kind]), el('blockquote', anchor.exact));
    const form = el('form'), input = el('textarea'); input.required = true; input.maxLength = kind === 'ask' ? 2000 : 6000;
    input.placeholder = kind === 'ask' ? '어떤 부분이 궁금한가요?' : kind === 'proposal' ? '수정 이유' : '메모'; input.setAttribute('aria-label', input.placeholder);
    const replacement = el('textarea'); replacement.maxLength = 6000; replacement.required = true; replacement.value = anchor.exact; replacement.setAttribute('aria-label', '제안하는 문장');
    input.disabled = !user; replacement.disabled = !user;
    if (kind === 'proposal') form.append(el('label', '제안하는 문장'), replacement);
    const submit = el('button', kind === 'ask' ? '질문하기' : '남기기'); submit.type = 'submit';
    submit.disabled = !user || (kind === 'ask' && !config.aiReady);
    if (kind === 'ask' && !config.aiReady) content.append(el('p', 'AI 질문 연결을 준비하고 있습니다.'));
    form.append(input, submit); content.append(form); input.focus();
    form.addEventListener('submit', async event => {
      event.preventDefault(); submit.disabled = true;
      try {
        if (kind === 'ask') {
          message('관련 절을 참고해 답변을 준비하고 있습니다.');
          const data = await api('/api/ask', { method: 'POST', body: JSON.stringify({ page: pageName, revision, anchor, question: input.value }) });
          const answer = el('section', undefined, 'book-collab-answer'); answer.append(el('strong', 'AI 답변'), el('p', data.answer));
          for (const source of data.sources) { const link = el('a', `[${source.id}] ${source.title}`); link.href = '/course/' + source.page + (source.section ? '#' + source.section : ''); answer.append(link); }
          content.querySelector('.book-collab-answer')?.remove(); content.append(answer); message('AI 답변은 교재 본문에 반영되지 않습니다.');
        } else {
          await api('/api/threads', { method: 'POST', body: JSON.stringify({ page: pageName, revision, anchor, kind, body: input.value, replacement: replacement.value }) }); await load();
        }
      } catch (error) { message(error.message); } finally { submit.disabled = false; }
    });
  }
  authUI();
  if (msal?.getAllAccounts().length) {
    try { user = await api('/api/me'); authUI(); } catch { /* The explicit login button refreshes expired sessions. */ }
  }
}
