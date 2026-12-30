interface SavedPassageItem {
  hash: string;
  quote: string;
}

interface PassageSelection {
  url: string;
  hash: string;
  quote: string;
  fullQuote: string;
  context: string;
  block: HTMLElement;
}

interface LocalReceiptRecord {
  number: number;
  url: string;
  mode: 'question' | 'correction';
  chapter: string;
  anchor: string;
  title: string;
  quote?: string;
  createdAt: number;
}

interface GithubIssueRow {
  number: number;
  title: string;
  pull_request?: unknown;
  labels?: Array<{ name?: string }>;
}

(() => {
  const article = document.querySelector<HTMLElement>('article');
  const tools = document.querySelector<HTMLElement>('#reader-tools');
  const picker = document.querySelector<HTMLButtonElement>('#choose-passage');
  if (!article || !tools || !picker) return;
  const articleEl = article;
  const toolsEl = tools;
  const pickerEl = picker;

  const revision = document.querySelector<HTMLMetaElement>('meta[name="book-source-commit"]')?.content || '';
  const repo = toolsEl.dataset.repo || '';
  const chapterSlug = toolsEl.dataset.chapter || '';
  const tag = '[' + chapterSlug + ']';
  const passages = [...articleEl.querySelectorAll<HTMLElement>('[data-passage]')];
  const focusable = passages.filter(passage => !passage.hasAttribute('tabindex'));
  const formerPassages = new Map<string, HTMLElement>(
    passages
      .filter(block => Boolean(block.dataset.formerPassage))
      .map(block => [block.dataset.formerPassage!, block])
  );
  const savedList = document.querySelector<HTMLUListElement>('#saved-passage-list');
  const savedStatus = document.querySelector<HTMLElement>('#saved-passages-status');
  const savedKey = 'vliw-saved:' + chapterSlug;
  const receiptPrefix = 'vliw-receipt:';
  const receiptChapterPrefix = receiptPrefix + chapterSlug + ':';
  const receiptTtlMs = 30 * 24 * 60 * 60 * 1000;
  let picking = false;
  let selection: PassageSelection | undefined;
  let statusTimer: ReturnType<typeof setTimeout> | undefined;

  const menu = document.createElement('div');
  menu.className = 'passage-actions';
  menu.hidden = true;
  menu.setAttribute('role', 'group');
  menu.setAttribute('aria-label', '선택한 본문 공유');
  const preview = document.createElement('p');
  preview.className = 'passage-preview';
  menu.append(preview);

  function button(label: string, callback: () => void): HTMLButtonElement {
    const node = document.createElement('button');
    node.type = 'button';
    node.textContent = label;
    node.addEventListener('click', callback);
    menu.append(node);
    return node;
  }

  function link(label: string): HTMLAnchorElement {
    const node = document.createElement('a');
    node.textContent = label;
    menu.append(node);
    return node;
  }

  const status = document.createElement('p');
  status.className = 'passage-status';
  status.setAttribute('role', 'status');

  function announce(message: string): void {
    clearTimeout(statusTimer);
    status.textContent = message;
    statusTimer = setTimeout(() => { status.textContent = ''; }, 5000);
  }

  const fallback = document.createElement('textarea');
  fallback.readOnly = true;
  fallback.hidden = true;
  fallback.setAttribute('aria-label', '복사할 내용');

  function close(): void {
    stopPicking();
    if (menu.contains(document.activeElement) && selection) focusPassage(selection.block);
    menu.hidden = true;
    selection = undefined;
  }

  function focusPassage(block: HTMLElement): void {
    if (!block.hasAttribute('tabindex')) {
      block.tabIndex = -1;
      block.addEventListener('blur', () => {
        if (!picking) block.removeAttribute('tabindex');
      }, { once: true });
    }
    block.focus({ preventScroll: true });
  }

  async function copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text);
      close();
      announce('클립보드에 복사했습니다.');
    } catch {
      fallback.value = text;
      fallback.hidden = false;
      fallback.select();
      announce('복사할 내용을 선택했습니다. 기기의 복사 기능을 사용해 주세요.');
    }
  }

  const copyLink = button('링크 복사', () => { if (selection) void copy(selection.url); });
  button('인용문과 링크 복사', () => { if (selection) void copy(selection.context); });
  const saveButton = button('문단 저장', savePassage);
  const question = link('질문하기');
  const correction = link('수정 제안');
  for (const [entry, mode] of [[question, 'question'], [correction, 'correction']] as const) {
    entry.addEventListener('click', (event: MouseEvent) => {
      if (!toolsEl.dataset.intakeReady || !selection || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
      event.preventDefault();
      toolsEl.dispatchEvent(new CustomEvent('compose', {
        detail: {
          mode,
          anchor: selection.hash.slice(1),
          quote: selection.fullQuote,
        },
      }));
    });
  }
  button('닫기', close);
  menu.append(fallback);
  document.body.append(menu, status);
  pickerEl.hidden = false;
  renderSaved();

  function readSaved(): SavedPassageItem[] {
    try {
      const items: unknown = JSON.parse(localStorage.getItem(savedKey) || '[]');
      return Array.isArray(items)
        ? items.filter((item): item is SavedPassageItem =>
            Boolean(item && typeof item === 'object'
              && /^#[\w-]+$/.test(String((item as SavedPassageItem).hash))
              && typeof (item as SavedPassageItem).quote === 'string')
          ).slice(0, 50)
        : [];
    } catch {
      return [];
    }
  }

  function writeSaved(items: SavedPassageItem[]): boolean {
    try {
      localStorage.setItem(savedKey, JSON.stringify(items));
      renderSaved();
      return true;
    } catch {
      announce('이 브라우저에 문단을 저장할 수 없습니다.');
      return false;
    }
  }

  function savePassage(): void {
    if (!selection) return;
    const { hash, quote } = selection;
    const items = readSaved();
    if (items.some(item => item.hash === hash)) {
      announce('이미 저장한 위치입니다.');
      return;
    }
    if (items.length >= 50) {
      announce('저장은 장마다 50곳까지 가능합니다. 기존 저장을 삭제한 뒤 추가해 주세요.');
      return;
    }
    if (writeSaved([{ hash, quote }, ...items])) {
      close();
      announce('이 장의 ‘저장한 문단’에 추가했습니다.');
    }
  }

  function renderSaved(): void {
    if (!savedStatus || !savedList) return;
    const items = readSaved();
    savedStatus.hidden = items.length > 0;
    savedList.replaceChildren(...items.map(({ hash, quote }) => {
      const row = document.createElement('li');
      const entry = document.createElement('a');
      entry.href = hash;
      entry.textContent = quote;
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = '삭제';
      remove.setAttribute('aria-label', '저장 삭제: ' + quote);
      remove.addEventListener('click', () => {
        if (writeSaved(readSaved().filter(item => item.hash !== hash))) {
          savedList.closest('details')?.querySelector('summary')?.focus();
        }
      });
      row.append(entry, remove);
      return row;
    }));
  }
  window.addEventListener('storage', event => {
    if (event.key === savedKey) renderSaved();
    if (!event.key || event.key.startsWith(receiptChapterPrefix)) renderLocalReceipts();
  });

  /* ---------- 30-day instant local paragraph receipts ---------- */
  function readLocalReceipts(): LocalReceiptRecord[] {
    const now = Date.now();
    const valid: LocalReceiptRecord[] = [];
    try {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const k = localStorage.key(i);
        if (!k || !k.startsWith(receiptPrefix)) continue;
        try {
          const item = JSON.parse(localStorage.getItem(k) || 'null') as LocalReceiptRecord | null;
          if (!item || typeof item.createdAt !== 'number' || now - item.createdAt > receiptTtlMs || !Number.isSafeInteger(item.number)) {
            localStorage.removeItem(k);
            continue;
          }
          if (k.startsWith(receiptChapterPrefix) && item.chapter === chapterSlug) {
            valid.push(item);
          }
        } catch {
          localStorage.removeItem(k);
        }
      }
    } catch {
      return [];
    }
    return valid.sort((a, b) => a.createdAt - b.createdAt);
  }

  function renderLocalReceipts(): void {
    for (const old of articleEl.querySelectorAll('.reader-local-receipt')) old.remove();
    const receipts = readLocalReceipts();
    for (const item of receipts) {
      const target = document.getElementById(item.anchor)
        || formerPassages.get(item.anchor)
        || articleEl.querySelector<HTMLElement>(`[data-passage="${CSS.escape(item.anchor)}"]`);
      if (!target || !articleEl.contains(target)) continue;
      const card = document.createElement('div');
      card.className = 'reader-local-receipt';
      card.setAttribute('role', 'note');
      const kindLabel = item.mode === 'correction' ? '내 수정 제안' : '내 접수 질문';
      const badge = document.createElement('span');
      badge.className = 'reader-local-receipt-kind';
      badge.textContent = `${kindLabel} #${item.number}`;
      const issueLink = document.createElement('a');
      issueLink.href = item.url;
      issueLink.target = '_blank';
      issueLink.rel = 'noopener';
      issueLink.textContent = item.title || `#${item.number} GitHub에서 보기`;
      const dismiss = document.createElement('button');
      dismiss.type = 'button';
      dismiss.className = 'reader-local-receipt-dismiss';
      dismiss.textContent = '×';
      dismiss.setAttribute('aria-label', `${kindLabel} #${item.number} 표시 닫기`);
      dismiss.addEventListener('click', () => {
        try { localStorage.removeItem(receiptChapterPrefix + item.number); } catch {}
        card.remove();
      });
      card.append(badge, issueLink, dismiss);
      const host = target.closest('.table-scroll') || target;
      host.after(card);
    }
  }
  renderLocalReceipts();
  toolsEl.addEventListener('feedback-receipt-stored', () => renderLocalReceipts());

  function blockFor(node: Node | EventTarget | null): HTMLElement | null {
    const n = node as Node | null;
    const el = n?.nodeType === 1 ? (n as Element) : n?.parentElement;
    return (el?.closest('[data-passage]') as HTMLElement | null) || null;
  }

  function quoteText(fragment: ParentNode): string {
    for (const index of fragment.querySelectorAll('sub, sup')) {
      const prefix = index.tagName === 'SUB' ? '_' : '^';
      index.replaceWith(prefix + '(' + (index.textContent || '') + ')');
    }
    for (const lineBreak of fragment.querySelectorAll('br')) lineBreak.replaceWith('\n');
    for (const block of fragment.querySelectorAll('p, li, pre, figcaption')) block.after('\n');
    return (fragment.textContent || '').trim();
  }

  function choose(block: HTMLElement, quote: string, end: HTMLElement = block): void {
    const url = new URL(location.pathname, location.origin);
    url.hash = block === end && block.id ? block.id : (block.dataset.passage || '');
    const title = (articleEl.querySelector('h1')?.textContent || '').trim();
    const quoted = quote.trim().slice(0, 1200).split('\n').map(line => '> ' + line).join('\n');
    const context = quoted + '\n\n' + url.href + '\n원고 리비전 ' + revision;
    const excerpt = quote.trim().replace(/\s+/g, ' ');
    const shortQuote = excerpt.length > 112 ? excerpt.slice(0, 112) + '…' : excerpt;
    selection = { url: url.href, hash: url.hash, quote: shortQuote, fullQuote: quote.trim().slice(0, 1200), context, block };
    preview.textContent = shortQuote;
    saveButton.textContent = block === end ? '문단 저장' : '절 저장';
    question.href = repo + '/discussions/new?' + String(new URLSearchParams({
      category: 'q-a', title: tag + ' ', body: title + '\n\n' + context + '\n\n질문\n',
    }));
    correction.href = repo + '/issues/new?' + String(new URLSearchParams({
      template: 'correction.md', title: tag + ' ', body: title + '\n\n' + context + '\n\n제안하는 변경과 이유\n',
    }));
    fallback.hidden = true;
    status.textContent = '';
    menu.hidden = false;
  }

  // Bridge for ui-next.ts right-gutter floating paragraph toolbar
  toolsEl.addEventListener('passage-action', (event: Event) => {
    const detail = (event as CustomEvent<{ block?: HTMLElement; action?: string }>).detail;
    const block = detail?.block;
    if (!block || !articleEl.contains(block)) return;
    const extracted = quoteText(block.cloneNode(true) as ParentNode);
    choose(block, extracted);
    if (!selection) return;
    if (detail.action === 'copy') {
      void copy(selection.url);
    } else if (detail.action === 'save') {
      savePassage();
    } else if (detail.action === 'ask' || detail.action === 'correct') {
      const mode = detail.action === 'correct' ? 'correction' : 'question';
      if (toolsEl.dataset.intakeReady) {
        menu.hidden = true;
        toolsEl.dispatchEvent(new CustomEvent('compose', {
          detail: { mode, anchor: selection.hash.slice(1), quote: selection.fullQuote },
        }));
      } else {
        (mode === 'correction' ? correction : question).focus({ preventScroll: true });
      }
    }
  });

  // Keep the copy controls available when a mobile browser clears its text selection.
  function selectionChanged(): void {
    const current = getSelection();
    if (picking || !current?.rangeCount || current.isCollapsed) return;
    const range = current.getRangeAt(0);
    const start = blockFor(range.startContainer);
    const end = blockFor(range.endContainer);
    if (start && end && articleEl.contains(start) && articleEl.contains(end)) {
      const quote = quoteText(range.cloneContents());
      if (quote) choose(start, quote, end);
    }
  }
  document.addEventListener('selectionchange', selectionChanged);

  function stopPicking(): void {
    if (!picking) return;
    picking = false;
    articleEl.classList.remove('picking-passage');
    pickerEl.setAttribute('aria-pressed', 'false');
    for (const passage of focusable) passage.removeAttribute('tabindex');
  }

  pickerEl.addEventListener('click', () => {
    picking = true;
    articleEl.classList.add('picking-passage');
    for (const passage of focusable) passage.tabIndex = 0;
    const first = articleEl.querySelector<HTMLElement>('.passage-current, [data-passage]:target') || passages[0];
    first?.focus();
    first?.scrollIntoView({ block: 'center' });
    announce('문단을 탭하거나 Tab과 Enter로 고르세요.');
    menu.hidden = true;
    pickerEl.setAttribute('aria-pressed', 'true');
  });

  function pick(event: MouseEvent | KeyboardEvent): void {
    if (!picking || (event.type === 'keydown' && !['Enter', ' '].includes((event as KeyboardEvent).key))) return;
    const target = event.target as Element | null;
    if (!target || target.closest('a, button, summary, input, label, select, textarea')) return;
    const block = blockFor(target);
    if (!block) return;
    event.preventDefault();
    stopPicking();
    choose(block, quoteText(block.cloneNode(true) as ParentNode));
    copyLink.focus({ preventScroll: true });
  }

  articleEl.addEventListener('click', event => {
    if (picking) pick(event);
    else if (!getSelection()?.toString().trim()) close();
  });
  articleEl.addEventListener('keydown', pick);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (document.querySelector('.reader-intake[open]')) return;
      const wasPicking = picking;
      close();
      if (wasPicking) pickerEl.focus({ preventScroll: true });
    }
  });

  const notice = document.createElement('p');
  notice.className = 'passage-notice';
  notice.setAttribute('role', 'status');

  function reveal(explicitId?: string): void {
    notice.remove();
    articleEl.querySelector('.passage-current')?.classList.remove('passage-current');
    let id = explicitId;
    if (id === undefined) {
      try { id = decodeURIComponent(location.hash.slice(1)); } catch { return; }
    }
    if (!id) return;
    let target: HTMLElement | null | undefined = document.getElementById(id) || formerPassages.get(id);
    if (target?.hasAttribute('data-passage')) target.classList.add('passage-current');
    if (!target) {
      const oldSection = /^passage-([A-Za-z0-9_-]+)--[a-f0-9]{16}$/.exec(id)?.[1];
      if (!oldSection) return;
      target = document.getElementById(oldSection) || document.getElementById('chapter-start');
      if (!target) return;
      notice.textContent = '이 문단은 개정되었습니다. 이전에 속한 절을 표시합니다.';
      target.after(notice);
    }
    for (let node: HTMLElement | null = target; node; node = node.parentElement) {
      if (node.tagName === 'DETAILS') (node as HTMLDetailsElement).open = true;
    }
    target.scrollIntoView();
  }
  reveal();
  window.addEventListener('hashchange', () => reveal());
  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button) return;
    const rawTarget = event.target as Node | null;
    const origin = rawTarget?.nodeType === 1 ? (rawTarget as Element) : rawTarget?.parentElement;
    const linkEl = origin?.closest?.('a[href^="#"]');
    if (!linkEl) return;
    const rawHash = linkEl.getAttribute('href');
    if (!rawHash || rawHash.length < 2) return;
    let id: string;
    try { id = decodeURIComponent(rawHash.slice(1)); } catch { return; }
    if (!id) return;
    let current = '';
    try { current = decodeURIComponent(location.hash.slice(1)); } catch { current = location.hash.slice(1); }
    if (id === current) {
      event.preventDefault();
      reveal(id);
    } else {
      // Open enclosing <details> synchronously before the browser's native hash navigation.
      const target = document.getElementById(id) || formerPassages.get(id);
      for (let node: HTMLElement | null | undefined = target; node; node = node.parentElement) {
        if (node.tagName === 'DETAILS') (node as HTMLDetailsElement).open = true;
      }
    }
  });

  /* ---------- Print expansion & fitPrintContent ---------- */
  const scaledForPrint: Array<{ el: HTMLElement; zoom: string; maxWidth: string }> = [];
  function fitPrintContent(): void {
    const avail = articleEl.clientWidth || 640;
    if (avail <= 0) return;
    for (const box of articleEl.querySelectorAll<HTMLElement>('.table-scroll > table, .math, .af-math, .diagram-scroll > svg')) {
      const w = box.scrollWidth || box.getBoundingClientRect().width;
      if (w > avail + 4) {
        const ratio = Math.max(0.55, Math.min(0.98, (avail / w) * 0.98));
        scaledForPrint.push({ el: box, zoom: box.style.getPropertyValue('zoom'), maxWidth: box.style.maxWidth });
        box.style.setProperty('zoom', ratio.toFixed(3));
        box.style.maxWidth = 'none';
      }
    }
  }
  function restorePrintContent(): void {
    while (scaledForPrint.length) {
      const item = scaledForPrint.pop()!;
      if (item.zoom) item.el.style.setProperty('zoom', item.zoom);
      else item.el.style.removeProperty('zoom');
      item.el.style.maxWidth = item.maxWidth;
    }
  }

  window.addEventListener('beforeprint', () => {
    const expandToggle = document.querySelector<HTMLInputElement>('.print-expand');
    const shouldExpand = !expandToggle || expandToggle.checked;
    if (shouldExpand) {
      for (const drawer of articleEl.querySelectorAll<HTMLDetailsElement>('details.chapter-appendix:not([open])')) {
        drawer.dataset.printOpened = '1';
        drawer.open = true;
      }
    }
    fitPrintContent();
  });
  window.addEventListener('afterprint', () => {
    restorePrintContent();
    for (const drawer of articleEl.querySelectorAll<HTMLDetailsElement>('details.chapter-appendix[data-print-opened="1"]')) {
      delete drawer.dataset.printOpened;
      drawer.open = false;
    }
  });

  const discussionPanel = document.querySelector<HTMLDetailsElement>('#chapter-discussion');
  const questions = document.querySelector<HTMLUListElement>('#chapter-questions');
  const questionStatus = document.querySelector<HTMLElement>('#chapter-questions-status');
  const refresh = document.querySelector<HTMLButtonElement>('#refresh-questions');
  if (!discussionPanel || !questions || !questionStatus || !refresh) return;
  const discussionEl = discussionPanel;
  const questionsEl = questions;
  const questionStatusEl = questionStatus;
  const refreshEl = refresh;
  refreshEl.hidden = false;
  let refreshAfterLoad = false;
  const questionPageLimit = 2;

  async function readQuestions(endpoint: string): Promise<{ rows: GithubIssueRow[]; more: boolean; failed: boolean }> {
    const matches = new Map<number, GithubIssueRow>();
    let more = false;
    try {
      for (let page = 1; page <= questionPageLimit; page++) {
        const url = endpoint + '/issues?labels=textbook%20feedback%2Cquestion&state=all&per_page=100&sort=updated&direction=desc&page=' + page;
        const response = await fetch(url, { cache: 'no-store' });
        if (!response.ok) throw new Error(String(response.status));
        const rows = (await response.json()) as GithubIssueRow[];
        for (const row of rows) {
          if (Number.isSafeInteger(row?.number) && row.number > 0
              && typeof row.title === 'string' && row.title.startsWith(tag) && !row.pull_request
              && ['textbook feedback', 'question'].every(name => row.labels?.some(label => label.name === name))) {
            if (!matches.has(row.number)) matches.set(row.number, row);
          }
        }
        more = /<[^>]+>\s*;\s*rel="next"/i.test(response.headers.get('Link') || '');
        if (!more) break;
      }
      return { rows: [...matches.values()], more, failed: false };
    } catch {
      return { rows: [...matches.values()], more, failed: true };
    }
  }

  async function loadQuestions(): Promise<void> {
    if (!discussionEl.open || refreshEl.disabled) return;
    refreshEl.disabled = true;
    questionStatusEl.textContent = '최근 질문을 불러오는 중입니다.';
    const endpoint = repo.replace('https://github.com/', 'https://api.github.com/repos/');
    try {
      const { rows, failed, more } = await readQuestions(endpoint);
      questionsEl.replaceChildren(...rows.map(row => {
        const item = document.createElement('li');
        const qLink = document.createElement('a');
        qLink.href = repo + '/issues/' + row.number;
        qLink.textContent = row.title.slice(tag.length).trim() || '질문 #' + row.number;
        item.append(qLink);
        return item;
      }));
      questionStatusEl.textContent = failed
        ? '일부 질문 목록을 불러오지 못했습니다. GitHub에서 확인할 수 있습니다.'
        : more
          ? '최근 두 페이지를 확인했습니다. 이전 질문은 GitHub에서 찾을 수 있습니다.'
          : rows.length ? '' : '이 장의 최근 질문을 찾지 못했습니다.';
    } finally {
      refreshEl.disabled = false;
      if (refreshAfterLoad) {
        refreshAfterLoad = false;
        void loadQuestions();
      }
    }
  }
  refreshEl.addEventListener('click', () => { void loadQuestions(); });
  discussionEl.addEventListener('toggle', () => { void loadQuestions(); });
  toolsEl.addEventListener('feedback-question-received', () => {
    if (refreshEl.disabled) refreshAfterLoad = true;
    else void loadQuestions();
  });
  window.addEventListener('focus', () => { void loadQuestions(); });
  window.addEventListener('pageshow', event => { if (event.persisted) void loadQuestions(); });
})();
