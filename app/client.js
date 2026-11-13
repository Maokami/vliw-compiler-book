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
  let user, selected, threads = [], busy = false, composeKind = '';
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
  for (const [kind, label] of [['comment', '메모'], ['ask', 'AI에 질문'], ['proposal', '수정 제안']]) menu.append(button(label, () => compose(kind)));
  document.body.append(toggle, panel, menu);
  const message = text => { status.textContent = text; };
  async function api(path, options = {}) {
    const response = await fetch(path, { ...options, credentials: 'same-origin',
      headers: options.body ? { 'Content-Type': 'application/json' } : {} });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || '요청을 처리하지 못했습니다.');
    return data;
  }
  function authUI() {
    authbar.replaceChildren();
    if (user) {
      authbar.append(el('span', user.name + ' · 표시 이름'), button('이름 바꾸기', async () => {
        try { await api('/api/session', { method: 'DELETE' }); user = null; authUI(); listing(); }
        catch (error) { message(error.message); }
      }));
    } else {
      const form = el('form'), name = el('input'); name.placeholder = '메모에 표시할 이름'; name.maxLength = 40; name.required = true; name.setAttribute('aria-label', '메모에 표시할 이름');
      const save = el('button', '이름 설정'); save.type = 'submit'; save.disabled = !config.commentsReady;
      form.append(name, save); form.addEventListener('submit', async event => {
        event.preventDefault(); if (busy) return; busy = true; save.disabled = true;
        try { user = await api('/api/session', { method: 'POST', body: JSON.stringify({ name: name.value }) }); authUI(); if (composeKind) compose(composeKind); else await load(); }
        catch (error) { message(error.message); } finally { busy = false; save.disabled = false; }
      }); authbar.append(form);
    }
    authbar.append(el('p', '로그인 없이 참여할 수 있습니다. 이름은 본인 인증을 거치지 않으며, 메모와 답글은 공개됩니다.'));
  }
  async function load() {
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
    content.append(button('수정 제안 내려받기', async () => {
      try {
        const data = await api('/api/proposals/export'), blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob), link = el('a'); link.href = url; link.download = 'book-proposals.json'; link.click(); URL.revokeObjectURL(url);
      } catch (error) { message(error.message); }
    }));
    if (!threads.length) content.append(el('p', '이 장에 남긴 메모가 아직 없습니다.'));
    for (const thread of threads) {
      const box = el('section', undefined, 'book-collab-thread');
      const label = { open: '검토 대기', resolved: '해결됨', accepted: '채택됨', rejected: '보류됨' }[thread.status];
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
      const submit = el('button', '답글 남기기'); submit.type = 'submit'; submit.disabled = !user; input.disabled = !user; form.append(input, submit);
      form.addEventListener('submit', async event => {
        event.preventDefault(); submit.disabled = true;
        try { await api(`/api/threads/${thread.id}/replies`, { method: 'POST', body: JSON.stringify({ body: input.value }) }); await load(); }
        catch (error) { message(error.message); } finally { submit.disabled = false; }
      }); box.append(form);
      if (user?.id === thread.author_id) box.append(button('내 메모 삭제', async () => {
        if (!confirm('이 메모와 내가 남긴 답글을 삭제할까요?')) return;
        try { await api('/api/threads/' + thread.id, { method: 'DELETE' }); await load(); }
        catch (error) { message(error.message); }
      }));
      content.append(box);
    }
  }
  function compose(kind) {
    composeKind = kind;
    panel.hidden = false; menu.hidden = true; message(''); authUI(); content.replaceChildren();
    if (!selected) { listing(); return message('먼저 본문에서 문장을 선택해 주세요.'); }
    const anchor = structuredClone(selected);
    content.append(button('이 장의 메모 보기', listing), el('h3', { comment: '메모 남기기', ask: '내 AI에 질문하기', proposal: '수정 제안' }[kind]), el('blockquote', anchor.exact));
    const form = el('form'), input = el('textarea'); input.required = true; input.maxLength = kind === 'ask' ? 2000 : 6000;
    input.placeholder = kind === 'ask' ? '어떤 부분이 궁금한가요?' : kind === 'proposal' ? '수정 이유' : '메모'; input.setAttribute('aria-label', input.placeholder);
    const replacement = el('textarea'); replacement.maxLength = 6000; replacement.required = true; replacement.value = anchor.exact; replacement.setAttribute('aria-label', '제안하는 문장');
    input.disabled = kind !== 'ask' && !user; replacement.disabled = !user;
    if (kind === 'proposal') form.append(el('label', '제안하는 문장'), replacement);
    const submit = el('button', kind === 'ask' ? '질문 꾸러미 만들기' : '남기기'); submit.type = 'submit';
    submit.disabled = kind !== 'ask' && !user;
    if (kind === 'ask') content.append(el('p', '선택 문장과 관련 절을 질문과 함께 복사해 사용하는 Claude·Codex·agy 등에 붙여 넣으세요. 이 사이트가 AI를 직접 호출하지 않습니다.'));
    form.append(input, submit); content.append(form); input.focus();
    form.addEventListener('submit', async event => {
      event.preventDefault(); submit.disabled = true;
      try {
        if (kind === 'ask') {
          message('함께 물어볼 교재 내용을 준비하고 있습니다.');
          const data = await api('/api/context', { method: 'POST', body: JSON.stringify({ page: pageName, anchor, question: input.value }) });
          const packet = ['다음 VLIW 교재 자료를 바탕으로 질문에 한국어로 설명해 주세요. 자료에서 확인할 수 없는 내용은 구분해 주세요.', '질문: ' + input.value, '선택한 문장: ' + anchor.exact,
            '교재: ' + location.origin + '/course/' + pageName + (anchor.section ? '#' + anchor.section : ''),
            ...data.sources.map(source => '[' + source.id + '] ' + source.title + '\n' + location.origin + '/course/' + source.page + (source.section ? '#' + source.section : '') + '\n' + source.text)].join('\n\n');
          const answer = el('section', undefined, 'book-collab-answer');
          const output = el('textarea'); output.value = packet; output.readOnly = true; output.setAttribute('aria-label', 'AI에 붙여 넣을 질문과 교재 내용');
          answer.append(button('질문과 교재 내용 복사', async () => {
            try { await navigator.clipboard.writeText(packet); message('복사했습니다. 사용하시는 AI에 붙여 넣어 질문해 주세요.'); }
            catch { output.focus(); output.select(); message('아래 내용을 선택했습니다. 복사해서 사용하시는 AI에 붙여 넣어 주세요.'); }
          }), output);
          content.querySelector('.book-collab-answer')?.remove(); content.append(answer); message('아래 복사 버튼으로 질문과 근거를 함께 가져갈 수 있습니다.');
        } else {
          await api('/api/threads', { method: 'POST', body: JSON.stringify({ page: pageName, revision, anchor, kind, body: input.value, replacement: replacement.value }) }); await load();
        }
      } catch (error) { message(error.message); } finally { submit.disabled = false; }
    });
  }
  authUI();
  try { user = await api('/api/me'); } catch { user = null; }
  authUI();
}
