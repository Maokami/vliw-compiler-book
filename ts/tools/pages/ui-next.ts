// PL vNext reader experience for VLIW Compiler Textbook (data-book-id="vliw-compiler-book"):
// - 4-color highlights & fuzzy-relocating personal notes + right-lane live note rail + MD/JSON export-import
// - ⌘K / Ctrl+K command palette across chapters, sections, definitions/properties/algorithms/tables, terms, and personal notes
// - 3-mode OS-independent dark theme toggle (html[data-textbook-dark] + data-theme sync)
// - Right .context-lane section scrollspy + ↑ 맨 위 + cover resume chip ("이어 읽기")
// - Right-gutter floating paragraph toolbar (.passage-gutter-actions)
// - Cross-reference hover preview (#xref-preview) & glossary term popovers (#term-popover)
// - Print action + .print-expand toggle + PDF volume download menu

type HighlightColor = 'amber' | 'mint' | 'sky' | 'rose';
type ThemeMode = 'system' | 'light' | 'dark';

interface PersonalAnnotation {
  id: string;
  unitPath: string;
  passageId: string;
  order: number;
  section: string;
  sectionId: string;
  startOffset: number;
  endOffset: number;
  exactQuote: string;
  prefix: string;
  suffix: string;
  color: HighlightColor | null;
  note: string;
  createdAt: string;
  updatedAt: string;
}

interface ResolvedAnnotation {
  block: HTMLElement | null;
  start?: number;
  end?: number;
  score?: number;
  changed?: boolean;
}

interface ProjectionPart {
  node: Node;
  math: boolean;
  start: number;
  end: number;
}

interface CommandIndexEntry {
  kind: 'chapter' | 'section' | 'result' | 'term';
  ko: string;
  en?: string;
  number?: string;
  href: string;
}

interface IndexedCommandRow extends CommandIndexEntry {
  names: string[];
  text: string;
}

interface XrefEntry {
  title: string;
  number?: string;
  section?: string;
  summary: string;
}

interface GlossaryEntry {
  ko: string;
  en?: string;
  symbol?: string;
  meaning_ko: string;
  first_href: string;
  glossary_href: string;
}

interface RecentReadingState {
  unit: string;
  sectionId: string;
  title: string;
}

const PDF_RELEASE_BASE = 'https://github.com/Maokami/vliw-compiler-book/releases/download/pdf-latest/';
const PDF_VOLUMES: ReadonlyArray<readonly [string, string]> = [
  ['vliw-book-ko.pdf', '전체 교재 통합본 (1–15장 · 부록 A·B)'],
  ['vliw-part1-ko.pdf', '제1부 · 기계 (1–3장)'],
  ['vliw-part2-ko.pdf', '제2부 · 블록과 루프 (4–7장)'],
  ['vliw-part3-ko.pdf', '제3부 · 일반 VLIW 확장 (8–11장)'],
  ['vliw-part4-ko.pdf', '제4부 · 가속기 (12–13장)'],
  ['vliw-part5-ko.pdf', '제5부 · 신뢰와 현재 (14–15장)'],
  ['vliw-appendix-ko.pdf', '부록 A·B · 요약표 · 용어집'],
];

function currentPageFile(): string {
  const pop = decodeURIComponent(location.pathname.split('/').pop() || 'index.html');
  return /\.html$/.test(pop) ? pop : (pop ? pop + '.html' : 'index.html');
}

function makeEl<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  textContent: string = '',
  className: string = ''
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (textContent) node.textContent = textContent;
  if (className) node.className = className;
  return node;
}

function makeBtn(label: string, onClick?: (event: MouseEvent) => void, className: string = ''): HTMLButtonElement {
  const btn = makeEl('button', label, className);
  btn.type = 'button';
  if (onClick) btn.addEventListener('click', onClick);
  return btn;
}

/* =========================================================================
 * 1. Personal Highlights & Fuzzy-Relocating Notes (vliw-reader:annotations:v1)
 * ========================================================================= */
(() => {
  const main = document.querySelector<HTMLElement>('main');
  const article = main?.querySelector<HTMLElement>('article.book');
  if (!main || !article) return;
  const mainEl = main;
  const articleEl = article;

  const pageFile = currentPageFile();
  const isChapter = /^(?:ch\d\d-[a-z0-9-]+|ap[A-Z]-[a-z0-9-]+)\.html$/.test(pageFile);
  const unitPath = isChapter ? pageFile : '';
  const storageKey = 'vliw-reader:annotations:v1';
  const colors = new Map<HighlightColor, string>([
    ['amber', '노랑'],
    ['mint', '초록'],
    ['sky', '파랑'],
    ['rose', '분홍'],
  ]);
  const drawerTitle = '하이라이트·메모';
  const closeLabel = '닫기';
  const noteLabel = '메모';
  const missingLabel = '원문 변경됨';
  const excluded = 'button,input,select,textarea,script,style,[contenteditable],.widget,[data-widget],[data-reservation-demo],.reader-tools,.vliw-reader-bar,.pl-note-badge,.reader-local-receipt,nav,.pager';

  function getBlocks(): HTMLElement[] {
    return [...articleEl.querySelectorAll<HTMLElement>('[data-passage][id]')];
  }

  function createDialog(label: string, className: string): HTMLDialogElement {
    const node = makeEl('dialog', '', className);
    node.setAttribute('aria-label', label);
    document.body.append(node);
    return node;
  }

  function openModal(node: HTMLDialogElement, trigger?: HTMLElement | null): void {
    if (node.open) return;
    document.dispatchEvent(new Event('reader-dismiss'));
    node.showModal();
    node.addEventListener('close', () => {
      if (!document.querySelector('dialog[open]') && document.activeElement === document.body &&
          trigger?.getClientRects().length) {
        trigger.focus({ preventScroll: true });
      }
    }, { once: true });
  }

  const status = makeEl('div', '', 'pl-annotations-status');
  status.setAttribute('role', 'status');
  const toolbar = makeEl('div', '', 'pl-highlight-toolbar');
  toolbar.hidden = true;
  toolbar.setAttribute('role', 'group');
  toolbar.setAttribute('aria-label', drawerTitle);
  toolbar.setAttribute('aria-keyshortcuts', 'Alt+H');
  document.body.append(toolbar, status);

  const drawer = createDialog(drawerTitle, 'pl-annotation-dialog pl-annotation-drawer');
  const editor = createDialog(noteLabel, 'pl-annotation-dialog pl-note-editor');
  let launch: HTMLButtonElement | undefined;
  let selection: PersonalAnnotation[] | null = null;
  let selectedMark: HTMLElement | null = null;
  let positionFrame = 0;
  const countBadge = makeEl('span', '(0)', 'pl-annotations-count');
  const locations = new Map<string, ResolvedAnnotation>();

  function unpack(payload: unknown): PersonalAnnotation[] {
    if (!payload || typeof payload !== 'object' || (payload as { version?: unknown }).version !== 1 ||
        !Array.isArray((payload as { items?: unknown }).items)) {
      throw new Error('Invalid backup');
    }
    return ((payload as { items: unknown[] }).items).map((raw): PersonalAnnotation => {
      if (!raw || typeof raw !== 'object') throw new Error('Invalid annotation');
      const item = raw as Record<string, unknown>;
      const reqStrings = ['id', 'unitPath', 'passageId', 'exactQuote', 'prefix', 'suffix', 'note', 'createdAt', 'updatedAt'];
      if (!reqStrings.every(field => typeof item[field] === 'string') ||
          !/^[a-zA-Z0-9_-]{1,128}$/.test(item.id as string) ||
          !/^(?:ch\d\d-[a-z0-9-]+|ap[A-Z]-[a-z0-9-]+)\.html$/.test(item.unitPath as string) ||
          !(item.passageId as string) || !(item.exactQuote as string) ||
          !(item.color === null || colors.has(item.color as HighlightColor)) ||
          !(item.color || item.note) ||
          !Number.isFinite(Date.parse(item.createdAt as string)) ||
          !Number.isFinite(Date.parse(item.updatedAt as string)) ||
          !Number.isSafeInteger(item.startOffset) || (item.startOffset as number) < 0 ||
          item.endOffset !== (item.startOffset as number) + (item.exactQuote as string).length) {
        throw new Error('Invalid annotation');
      }
      return {
        id: item.id as string,
        unitPath: item.unitPath as string,
        passageId: item.passageId as string,
        startOffset: item.startOffset as number,
        endOffset: item.endOffset as number,
        exactQuote: item.exactQuote as string,
        prefix: item.prefix as string,
        suffix: item.suffix as string,
        color: (item.color as HighlightColor | null),
        note: item.note as string,
        createdAt: item.createdAt as string,
        updatedAt: item.updatedAt as string,
        order: Number.isSafeInteger(item.order) && (item.order as number) >= 0 ? (item.order as number) : Number.MAX_SAFE_INTEGER,
        section: typeof item.section === 'string' ? item.section : '',
        sectionId: typeof item.sectionId === 'string' ? item.sectionId : '',
      };
    });
  }

  function readStorage(): PersonalAnnotation[] {
    const raw = localStorage.getItem(storageKey);
    return raw === null ? [] : unpack(JSON.parse(raw));
  }

  function notify(msg: string): void {
    status.textContent = msg;
  }

  let items: PersonalAnnotation[] = [];
  try {
    items = readStorage();
  } catch {
    notify('개인 주석을 읽을 수 없습니다.');
  }

  function updateStorage(
    change: (prev: PersonalAnnotation[]) => PersonalAnnotation[] | null,
    feedback: (msg: string) => void = notify
  ): boolean {
    try {
      const next = change(readStorage());
      if (next === null) {
        feedback('다른 탭에서 이 주석을 삭제했습니다.');
        return false;
      }
      localStorage.setItem(storageKey, JSON.stringify({ version: 1, items: next }));
      items = next;
    } catch {
      feedback('기기에 저장할 수 없습니다. 저장 공간을 확인해 주세요.');
      return false;
    }
    notify('');
    refresh();
    return true;
  }

  window.addEventListener('storage', event => {
    if (event.storageArea !== localStorage || (event.key !== storageKey && event.key !== null)) return;
    try {
      items = readStorage();
      refresh();
    } catch {
      notify('개인 주석을 동기화할 수 없습니다.');
    }
  });

  function projection(block: HTMLElement): { text: string; parts: ProjectionPart[] } {
    let text = '';
    const parts: ProjectionPart[] = [];
    function visit(node: Node): void {
      const isEl = node.nodeType === Node.ELEMENT_NODE;
      const math = isEl && (node as Element).matches('.katex,.math.inline,.math.display');
      if (node.nodeType === Node.TEXT_NODE || math) {
        const value = node.textContent || '';
        if (value) parts.push({ node, math, start: text.length, end: text.length + value.length });
        text += value;
      } else if (isEl && !(node as Element).matches(excluded) && (node === block || !(node as Element).matches('[data-passage]'))) {
        node.childNodes.forEach(visit);
      }
    }
    visit(block);
    return { text, parts };
  }

  function findHeadingFor(block: HTMLElement): HTMLElement | null {
    const secId = block.dataset.passage || '';
    if (secId) {
      const byId = document.getElementById(secId);
      if (byId && /^H[1-6]$/.test(byId.tagName)) return byId;
    }
    let cur: Element | null = block;
    while (cur && cur !== articleEl) {
      let prev = cur.previousElementSibling;
      while (prev) {
        if (/^H[23]$/.test(prev.tagName)) return prev as HTMLElement;
        prev = prev.previousElementSibling;
      }
      cur = cur.parentElement;
    }
    return null;
  }

  function buildAnchor(block: HTMLElement, text: string, start: number | undefined, end: number | undefined): PersonalAnnotation | null {
    if (start === undefined || end === undefined || !text.slice(start, end).trim() || !unitPath) return null;
    const now = new Date().toISOString();
    const heading = findHeadingFor(block);
    const blocks = getBlocks();
    return {
      id: crypto.randomUUID(),
      unitPath,
      passageId: block.id,
      order: blocks.indexOf(block),
      section: (heading?.textContent || '').trim(),
      sectionId: heading?.id || block.dataset.passage || '',
      startOffset: start,
      endOffset: end,
      exactQuote: text.slice(start, end),
      prefix: text.slice(Math.max(0, start - 48), start),
      suffix: text.slice(end, end + 48),
      color: null,
      note: '',
      createdAt: now,
      updatedAt: now,
    };
  }

  function selectionAnchor(range: Range, block: HTMLElement): PersonalAnnotation | null {
    const { text, parts } = projection(block);
    let start: number | undefined;
    let end: number | undefined;
    for (const part of parts) {
      if (!range.intersectsNode(part.node)) continue;
      const from = part.node === range.startContainer && !part.math ? part.start + range.startOffset : part.start;
      const to = part.node === range.endContainer && !part.math ? part.start + range.endOffset : part.end;
      if (from === to) continue;
      start ??= from;
      end = to;
    }
    return buildAnchor(block, text, start, end);
  }

  function findPassage(id: string): HTMLElement | null {
    const direct = document.getElementById(id);
    if (direct?.matches('[data-passage]')) return direct;
    const former = articleEl.querySelector<HTMLElement>(`[data-former-passage="${CSS.escape(id)}"]`);
    return former || (direct?.closest('[data-passage]') as HTMLElement | null) || null;
  }

  function matchesInBlock(
    item: PersonalAnnotation,
    block: HTMLElement,
    project: (b: HTMLElement) => { text: string; parts: ProjectionPart[] }
  ): Array<{ block: HTMLElement; start: number; end: number; score: number }> {
    const { text } = project(block);
    const quote = item.exactQuote;
    const candidates: Array<{ block: HTMLElement; start: number; end: number; score: number }> = [];
    for (let index = text.indexOf(quote); index !== -1; index = text.indexOf(quote, index + 1)) {
      const before = text.slice(Math.max(0, index - item.prefix.length), index);
      const after = text.slice(index + quote.length, index + quote.length + item.suffix.length);
      let score = 0;
      while (score < before.length && before.at(-1 - score) === item.prefix.at(-1 - score)) score++;
      for (let i = 0; i < after.length && after[i] === item.suffix[i]; i++) score++;
      candidates.push({ block, start: index, end: index + quote.length, score });
    }
    return candidates;
  }

  function resolveAnnotation(
    item: PersonalAnnotation,
    project: (b: HTMLElement) => { text: string; parts: ProjectionPart[] }
  ): ResolvedAnnotation {
    const target = findPassage(item.passageId);
    const local = target ? matchesInBlock(item, target, project) : [];
    const exact = local.find(m => m.start === item.startOffset && m.score === item.prefix.length + item.suffix.length);
    if (exact) return exact;
    if (item.exactQuote.trim().length >= 8) {
      const elsewhere = getBlocks().filter(b => b !== target).flatMap(b => matchesInBlock(item, b, project));
      const all = [...local, ...elsewhere].sort((a, b) => b.score - a.score);
      const top = all[0]?.score !== all[1]?.score ? all[0] : null;
      if (top && top.score >= 12) return top;
    }
    return { block: target, changed: true };
  }

  function sameRange(rows: PersonalAnnotation[], cand: PersonalAnnotation): PersonalAnnotation | undefined {
    return rows.find(row => {
      if (row.unitPath !== cand.unitPath || row.exactQuote !== cand.exactQuote) return false;
      const match = resolveAnnotation(row, projection);
      return !match.changed && match.block?.id === cand.passageId &&
        match.start === cand.startOffset && match.end === cand.endOffset;
    });
  }

  function saveSelection(
    rows: PersonalAnnotation[],
    cand: PersonalAnnotation,
    changes: Partial<Pick<PersonalAnnotation, 'color' | 'note'>>
  ): PersonalAnnotation[] {
    const existing = sameRange(rows, cand) || cand;
    return [
      ...rows.filter(row => row.id !== existing.id),
      { ...existing, ...changes, updatedAt: new Date().toISOString() },
    ];
  }

  function wrapMark(node: Node, item: PersonalAnnotation): void {
    const el = makeEl('mark', '', 'pl-user-highlight');
    el.dataset.hlId = item.id;
    if (item.color) el.dataset.hlColor = item.color;
    node.parentNode?.insertBefore(el, node);
    el.append(node);
  }

  function paintBlock(
    ranges: Array<{ start: number; end: number; item: PersonalAnnotation }>,
    parts: ProjectionPart[]
  ): void {
    for (const { node, math, start, end } of parts) {
      const overlaps = ranges.filter(r => r.start < end && r.end > start);
      if (!overlaps.length) continue;
      if (math) {
        for (const { item } of overlaps) wrapMark(node, item);
        continue;
      }
      const boundaries = [...new Set([
        start,
        end,
        ...overlaps.flatMap(r => [Math.max(start, r.start), Math.min(end, r.end)]),
      ])].sort((a, b) => a - b);
      let textNode: Text | null = node as Text;
      for (let i = 1; i < boundaries.length && textNode; i++) {
        const from = boundaries[i - 1], to = boundaries[i];
        const tail: Text | null = to < end ? textNode.splitText(to - from) : null;
        for (const r of overlaps) {
          if (r.start <= from && r.end >= to) wrapMark(textNode, r.item);
        }
        textNode = tail;
      }
    }
  }

  const rail = makeEl('aside', '', 'pl-note-rail');
  rail.setAttribute('aria-label', '읽는 곳의 개인 메모');

  function updateRail(): void {
    positionFrame = 0;
    if (!rail.isConnected || !rail.parentElement?.getClientRects().length || rail.contains(document.activeElement)) return;
    const visible = items.filter(item => {
      const block = locations.get(item.id)?.block;
      if (!item.note || !block?.getClientRects().length) return false;
      const rect = block.getBoundingClientRect();
      return rect.bottom > 64 && rect.top < innerHeight;
    });
    const sig = JSON.stringify(visible.map(item => [item.id, item.note]));
    if (rail.dataset.visible === sig) return;
    rail.dataset.visible = sig;
    rail.replaceChildren(...visible.map(item => {
      const card = makeEl('article', '', 'pl-note-card');
      card.append(makeEl('p', item.note), makeBtn('메모 편집', e => editNote(item, e.currentTarget as HTMLElement)));
      return card;
    }));
  }

  function scheduleRail(): void {
    if (!positionFrame) positionFrame = requestAnimationFrame(updateRail);
  }
  addEventListener('scroll', scheduleRail, { passive: true });
  addEventListener('resize', scheduleRail, { passive: true });
  document.addEventListener('toggle', scheduleRail, true);

  function refresh(): void {
    const parents = new Set<Node>();
    for (const el of articleEl.querySelectorAll('.pl-user-highlight')) {
      if (el.parentNode) parents.add(el.parentNode);
      el.replaceWith(...el.childNodes);
    }
    for (const p of parents) if (p.isConnected) p.normalize();
    for (const badge of articleEl.querySelectorAll('.pl-note-badge')) badge.remove();
    locations.clear();
    const cache = new Map<HTMLElement, { text: string; parts: ProjectionPart[] }>();
    const project = (b: HTMLElement) => {
      if (!cache.has(b)) cache.set(b, projection(b));
      return cache.get(b)!;
    };
    const ranges = new Map<HTMLElement, Array<{ start: number; end: number; item: PersonalAnnotation }>>();
    for (const item of items.filter(i => i.unitPath === unitPath)) {
      const match = resolveAnnotation(item, project);
      locations.set(item.id, match);
      const { block, changed } = match;
      if (block && item.note) {
        const badge = makeBtn('메모', e => editNote(item, e.currentTarget as HTMLElement), 'pl-note-badge');
        block.after(badge);
      }
      if (!block || changed || !item.color || match.start === undefined || match.end === undefined) continue;
      const list = ranges.get(block) || [];
      list.push({ start: match.start, end: match.end, item });
      ranges.set(block, list);
    }
    for (const [block, highlights] of ranges) paintBlock(highlights, project(block).parts);
    countBadge.textContent = '(' + items.length + ')';
    scheduleRail();
    if (drawer.open) renderList();
    document.dispatchEvent(new Event('reader-annotations-change'));
  }

  function colorButtons(chosen: HighlightColor | null, onSelect: (c: HighlightColor) => void): HTMLDivElement {
    const group = makeEl('div', '', 'pl-highlight-colors');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', '형광펜 색상');
    for (const [color, label] of colors) {
      const ctrl = makeBtn(label, () => onSelect(color));
      ctrl.dataset.hlColor = color;
      ctrl.setAttribute('aria-pressed', String(color === chosen));
      group.append(ctrl);
    }
    return group;
  }

  function hideToolbar(): void {
    toolbar.hidden = true;
    selection = null;
    selectedMark = null;
  }

  function placeToolbar(rect: DOMRect): void {
    toolbar.hidden = false;
    const width = toolbar.offsetWidth, height = toolbar.offsetHeight;
    const left = Math.min(rect.left, document.documentElement.clientWidth - width - 8);
    let top = rect.top - height - 8;
    if (top < 8) top = rect.bottom + 8;
    toolbar.style.left = Math.max(8, left) + 'px';
    toolbar.style.top = Math.max(8, Math.min(top, innerHeight - height - 8)) + 'px';
  }

  function cancelSelection(): void {
    getSelection()?.removeAllRanges();
    hideToolbar();
  }

  toolbar.addEventListener('pointerdown', event => {
    if ((event.target as Element | null)?.closest('button')) event.preventDefault();
  });

  let selectionFrame = 0;
  document.addEventListener('selectionchange', () => {
    if (!isChapter || selectionFrame) return;
    selectionFrame = requestAnimationFrame(() => {
      selectionFrame = 0;
      const current = getSelection();
      if (!current || current.isCollapsed) {
        if (selection && !toolbar.contains(document.activeElement)) hideToolbar();
        return;
      }
      if (document.querySelector('dialog[open]') || articleEl.classList.contains('picking-passage')) return;
      const range = current.getRangeAt(0);
      const blocks = getBlocks();
      const at = (node: Node): HTMLElement | null => {
        const base = node.nodeType === Node.ELEMENT_NODE ? (node as Element) : node.parentElement;
        if (!base || base.closest(excluded)) return null;
        return base.closest('[data-passage][id]') as HTMLElement | null;
      };
      const start = at(range.startContainer), end = at(range.endContainer);
      if (!start || !end || !blocks.includes(start) || !blocks.includes(end)) {
        hideToolbar();
        return;
      }
      const fromIdx = Math.min(blocks.indexOf(start), blocks.indexOf(end));
      const toIdx = Math.max(blocks.indexOf(start), blocks.indexOf(end));
      const chosen = blocks.slice(fromIdx, toIdx + 1)
        .map(b => selectionAnchor(range, b))
        .filter((x): x is PersonalAnnotation => Boolean(x));
      if (!chosen.length) {
        hideToolbar();
        return;
      }
      selection = chosen;
      selectedMark = null;
      toolbar.replaceChildren(
        colorButtons(null, color => {
          cancelSelection();
          updateStorage(prev => chosen.reduce((rows, item) => saveSelection(rows, item, { color }), prev));
        }),
        makeBtn(noteLabel, () => {
          cancelSelection();
          editNote(sameRange(items, chosen[0]) || { ...chosen[0], color: 'amber' }, start, chosen.slice(1));
        })
      );
      placeToolbar(range.getBoundingClientRect());
    });
  });

  articleEl.addEventListener('click', event => {
    const el = (event.target as Element | null)?.closest<HTMLElement>('.pl-user-highlight');
    if (!el || !getSelection()?.isCollapsed) return;
    const item = items.find(row => row.id === el.dataset.hlId);
    if (!item) return;
    selectedMark = el;
    selection = null;
    toolbar.replaceChildren(
      colorButtons(item.color, color => {
        hideToolbar();
        updateStorage(prev => prev.map(row => row.id === item.id ? { ...row, color, updatedAt: new Date().toISOString() } : row));
      }),
      makeBtn(noteLabel, () => editNote(item, el)),
      makeBtn('인용 복사', () => {
        void (async () => {
          try {
            await navigator.clipboard.writeText(item.exactQuote);
            notify('인용문을 복사했습니다.');
          } catch {
            notify('인용문을 복사할 수 없습니다.');
          }
        })();
      }),
      makeBtn('삭제', () => {
        hideToolbar();
        updateStorage(prev => prev.filter(row => row.id !== item.id));
      })
    );
    placeToolbar(el.getBoundingClientRect());
  });

  document.addEventListener('click', event => {
    if (selectedMark && !(event.target as Element | null)?.closest('.pl-user-highlight,.pl-highlight-toolbar')) hideToolbar();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !toolbar.hidden) hideToolbar();
    if (event.altKey && event.key.toLowerCase() === 'h' && !toolbar.hidden) {
      event.preventDefault();
      toolbar.querySelector('button')?.focus();
    }
  });
  document.addEventListener('reader-dismiss', hideToolbar);
  addEventListener('scroll', () => {
    if (selectedMark) placeToolbar(selectedMark.getBoundingClientRect());
    else if (selection && getSelection() && !getSelection()!.isCollapsed) {
      placeToolbar(getSelection()!.getRangeAt(0).getBoundingClientRect());
    }
  }, { passive: true });

  function editNote(item: PersonalAnnotation, trigger?: HTMLElement | null, extra: PersonalAnnotation[] = []): void {
    if (trigger?.matches('[data-passage]')) trigger.tabIndex = -1;
    const isExisting = items.some(row => row.id === item.id);
    let color: HighlightColor | null = item.color;
    const title = makeEl('h2', '개인 메모');
    const quote = makeEl('blockquote', [item.exactQuote, ...extra.map(r => r.exactQuote)].join('\n'));
    const field = makeEl('textarea');
    field.value = item.note;
    field.rows = 5;
    field.maxLength = 20000;
    field.setAttribute('aria-label', noteLabel);
    field.autofocus = true;
    const msg = makeEl('p', '', 'pl-annotation-message');
    msg.setAttribute('role', 'status');
    const feedback = (text: string) => { msg.textContent = text; };
    const actions = makeEl('div', '', 'pl-annotation-actions');
    const swatches = makeEl('div');
    function chooseColor(chosen: HighlightColor): void {
      color = chosen;
      swatches.replaceChildren(colorButtons(color, chooseColor));
    }
    swatches.replaceChildren(colorButtons(color, chooseColor));
    const commit = makeBtn('저장', () => {
      const note = field.value.trim();
      if (!color && !note) {
        feedback('메모를 입력하거나 형광펜 색상을 선택해 주세요.');
        return;
      }
      if (updateStorage(prev => {
        const changes = { color, note };
        let next: PersonalAnnotation[];
        if (isExisting) {
          if (!prev.some(row => row.id === item.id)) return null;
          next = prev.map(row => row.id === item.id ? { ...row, ...changes, updatedAt: new Date().toISOString() } : row);
        } else {
          next = saveSelection(prev, item, changes);
        }
        return extra.reduce((rows, row) => saveSelection(rows, row, { color: color || 'amber' }), next);
      }, feedback)) editor.close();
    });
    actions.append(commit, makeBtn(closeLabel, () => editor.close()));
    if (isExisting) {
      actions.append(makeBtn('삭제', () => {
        if (updateStorage(prev => prev.filter(row => row.id !== item.id), feedback)) editor.close();
      }));
    }
    editor.replaceChildren(title, quote, field, swatches, msg, actions);
    openModal(editor, trigger);
  }

  function chapterOrderRank(file: string): number {
    const ch = file.match(/^ch(\d\d)-/);
    if (ch) return Number(ch[1]);
    const ap = file.match(/^ap([A-Z])-/);
    if (ap) return 100 + ap[1].charCodeAt(0);
    return 999;
  }

  function orderedItems(): PersonalAnnotation[] {
    return [...items].sort((a, b) =>
      chapterOrderRank(a.unitPath) - chapterOrderRank(b.unitPath) ||
      a.unitPath.localeCompare(b.unitPath) ||
      a.order - b.order ||
      a.startOffset - b.startOffset
    );
  }

  function annotationHref(item: PersonalAnnotation, navigate: boolean = false): string {
    const url = new URL(item.unitPath, document.baseURI);
    const match = locations.get(item.id);
    url.hash = match?.block?.id || (match?.changed && item.sectionId) || item.passageId;
    if (navigate) url.searchParams.set('annotation', item.id);
    return url.href;
  }

  function goAnnotation(item: PersonalAnnotation): void {
    if (item.unitPath !== unitPath) {
      location.href = annotationHref(item, true);
      return;
    }
    const match = locations.get(item.id);
    const block = match?.block || document.getElementById(item.sectionId) || articleEl.querySelector('h1') || articleEl;
    if (match?.changed) notify(missingLabel);
    for (let el: HTMLElement | null = block; el; el = el.parentElement) {
      if (el.localName === 'details') (el as HTMLDetailsElement).open = true;
    }
    history.replaceState(history.state, '', annotationHref(item));
    const highlights = [...block.querySelectorAll<HTMLElement>('.pl-user-highlight')].filter(el => el.dataset.hlId === item.id);
    const target = highlights[0] || block;
    target.scrollIntoView({ block: 'center' });
    block.tabIndex = -1;
    block.focus({ preventScroll: true });
    for (const el of (highlights.length ? highlights : [block])) {
      el.classList.remove('pl-annotation-flash');
      requestAnimationFrame(() => el.classList.add('pl-annotation-flash'));
    }
  }

  function downloadFile(filename: string, content: string, type: string): void {
    const href = URL.createObjectURL(new Blob([content], { type }));
    const a = Object.assign(makeEl('a'), { href, download: filename });
    a.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  }

  function exportMarkdown(): string {
    let curChapter: string | undefined;
    let curSection: string | null = null;
    const chunks = ['# ' + drawerTitle];
    const esc = (s: string) => s.replace(/[\\`*_{}[\]<>#+.!|]/g, '\\$&');
    for (const item of orderedItems()) {
      if (curChapter !== item.unitPath) {
        curChapter = item.unitPath;
        curSection = null;
        chunks.push('## ' + curChapter.replace(/\.html$/, ''));
      }
      if (item.section && curSection !== item.section) {
        curSection = item.section;
        chunks.push('### ' + esc(curSection));
      }
      chunks.push(item.exactQuote.split('\n').map(line => '> ' + esc(line)).join('\n'));
      if (item.note) chunks.push(esc(item.note));
      chunks.push('[문단 열기](<' + annotationHref(item) + '>)');
    }
    return chunks.join('\n\n') + '\n';
  }

  const filters = makeEl('div', '', 'pl-annotation-actions');
  const search = makeEl('input');
  search.type = 'search';
  search.placeholder = '메모와 인용문 검색';
  search.setAttribute('aria-label', search.placeholder);
  const colorFilter = makeEl('select');
  colorFilter.setAttribute('aria-label', '색상 필터');
  colorFilter.append(
    ...([['', '모든 색상'], ...colors.entries()] as [string, string][]).map(([val, lbl]) =>
      Object.assign(makeEl('option', lbl), { value: val })
    )
  );
  const noteFilter = makeEl('select');
  noteFilter.setAttribute('aria-label', '메모 필터');
  noteFilter.append(
    ...([['', '모든 항목'], ['yes', '메모 있음'], ['no', '메모 없음']] as [string, string][]).map(([val, lbl]) =>
      Object.assign(makeEl('option', lbl), { value: val })
    )
  );
  const list = makeEl('ul', '', 'pl-annotation-list');
  const listMsg = makeEl('p', '', 'pl-annotation-message');
  listMsg.setAttribute('role', 'status');
  let wholeBook = !unitPath;
  const currentTab = makeBtn('현재 장', () => setScope(false));
  const allTab = makeBtn('전체 교재', () => setScope(true));
  currentTab.disabled = !unitPath;

  function setScope(all: boolean): void {
    wholeBook = all;
    currentTab.setAttribute('aria-pressed', String(!wholeBook));
    allTab.setAttribute('aria-pressed', String(wholeBook));
    renderList();
  }

  const normalize = (s: string) => s.normalize().toLowerCase().replace(/\s+/g, ' ').trim();
  const matchesQuery = (entry: PersonalAnnotation, q: string) => normalize(entry.note + ' ' + entry.exactQuote).includes(q);

  function renderList(): void {
    const q = normalize(search.value);
    const results = orderedItems().filter(item =>
      (wholeBook || item.unitPath === unitPath) &&
      (!colorFilter.value || item.color === colorFilter.value) &&
      (!noteFilter.value || Boolean(item.note) === (noteFilter.value === 'yes')) &&
      matchesQuery(item, q)
    );
    listMsg.textContent = results.length ? '' : '조건에 맞는 하이라이트·메모가 없습니다.';
    list.replaceChildren(...results.map(item => {
      const row = makeEl('li');
      const label = makeEl('small', item.unitPath.replace(/\.html$/, '') + (item.color ? ' · ' + colors.get(item.color) : ''));
      const quoteLink = makeEl('a', item.exactQuote);
      quoteLink.href = annotationHref(item, true);
      quoteLink.addEventListener('click', event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        drawer.close();
        goAnnotation(item);
      });
      row.append(label, quoteLink);
      if (item.note) row.append(makeEl('p', item.note));
      if (locations.get(item.id)?.changed) row.append(makeEl('span', missingLabel, 'pl-source-changed'));
      row.append(makeBtn('편집', e => editNote(item, e.currentTarget as HTMLElement)));
      return row;
    }));
  }

  search.oninput = colorFilter.onchange = noteFilter.onchange = renderList;
  filters.append(currentTab, allTab, search, colorFilter, noteFilter);

  const actions = makeEl('div', '', 'pl-annotation-actions');
  const fileInput = makeEl('input');
  fileInput.type = 'file';
  fileInput.accept = '.json,application/json';
  fileInput.hidden = true;
  const backupMsg = makeEl('p', '', 'pl-annotation-message');
  backupMsg.setAttribute('role', 'status');
  fileInput.addEventListener('change', () => {
    void (async () => {
      const file = fileInput.files?.[0];
      if (!file) return;
      try {
        const incoming = unpack(JSON.parse(await file.text()));
        if (updateStorage(prev => {
          const merged = new Map(prev.map(i => [i.id, i]));
          for (const item of incoming) {
            const old = merged.get(item.id);
            if (!old || Date.parse(item.updatedAt) > Date.parse(old.updatedAt)) merged.set(item.id, item);
          }
          return [...merged.values()];
        }, text => { backupMsg.textContent = text; })) {
          backupMsg.textContent = '백업을 가져왔습니다.';
        }
      } catch {
        backupMsg.textContent = '올바른 하이라이트·메모 백업이 아닙니다.';
      } finally {
        fileInput.value = '';
      }
    })();
  });
  actions.append(
    makeBtn('Markdown 내보내기', () => downloadFile('vliw-learning-notes.md', exportMarkdown(), 'text/markdown')),
    makeBtn('JSON 내보내기', () => downloadFile('vliw-learning-notes.json', JSON.stringify({ version: 1, items }, null, 2), 'application/json')),
    makeBtn('JSON 가져오기', () => fileInput.click()),
    makeBtn(closeLabel, () => drawer.close())
  );
  drawer.append(makeEl('h2', '내 하이라이트·메모'), filters, actions, fileInput, backupMsg, listMsg, list);

  function openDrawer(): void {
    setScope(wholeBook);
    openModal(drawer, launch);
    search.focus();
  }

  window.readerAnnotations = {
    mount(bar: HTMLElement, lane: HTMLElement | null): void {
      launch = makeBtn(drawerTitle, openDrawer, 'pl-annotations-launch');
      launch.setAttribute('aria-haspopup', 'dialog');
      launch.append(' ', countBadge);
      bar.append(launch);
      lane?.append(rail);
      const init = () => {
        refresh();
        const url = new URL(location.href);
        const targetId = url.searchParams.get('annotation');
        const found = targetId ? items.find(r => r.id === targetId && r.unitPath === unitPath) : undefined;
        if (found) requestAnimationFrame(() => goAnnotation(found));
      };
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
      else init();
    },
    note(block: HTMLElement): void {
      const { text } = projection(block);
      const cand = buildAnchor(block, text, 0, text.length);
      if (cand) editNote(sameRange(items, cand) || cand, block);
    },
    commands(query: string): ReaderAnnotationsCommand[] {
      const title = '내 하이라이트·메모 열기';
      const cmd: ReaderAnnotationsCommand[] = normalize(title + ' notes highlights 메모 형광펜').includes(query)
        ? [{ title, open: openDrawer }]
        : [];
      if (!query) return cmd;
      return [
        ...cmd,
        ...orderedItems().filter(i => matchesQuery(i, query)).map(i => ({
          title: noteLabel + ' · ' + (i.note || i.exactQuote).slice(0, 160),
          href: annotationHref(i, true),
          open: () => goAnnotation(i),
        })),
      ];
    },
  };

  void mainEl;
})();

/* =========================================================================
 * 2. Reader Control Bar, 3-Mode Dark Theme, ⌘K Palette, Context Lane,
 *    Cover Resume, Gutter Toolbar, Xref Previews, Term Popovers & PDF Menu
 * ========================================================================= */
(() => {
  const root = document.documentElement;
  const main = document.querySelector<HTMLElement>('main');
  const article = main?.querySelector<HTMLElement>('article.book');
  const h1 = article?.querySelector<HTMLElement>('h1');
  if (!main || !article || !h1 || article.querySelector('.vliw-reader-bar')) return;
  const mainEl = main;
  const articleEl = article;

  const pageFile = currentPageFile();
  const isCover = pageFile === 'index.html';
  const isChapter = /^(?:ch\d\d-[a-z0-9-]+|ap[A-Z]-[a-z0-9-]+)\.html$/.test(pageFile);
  const unitSlug = isChapter ? pageFile.replace(/\.html$/, '') : '';
  const annotations = window.readerAnnotations;

  const bar = makeEl('div', '', 'vliw-reader-bar');
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', '독자 학습 도구');
  const jumps = articleEl.querySelector('.reader-jumps');
  if (jumps) jumps.before(bar);
  else h1.after(bar);

  function readLocal<T>(key: string): T | null {
    try {
      const raw = localStorage.getItem('vliw-reader:' + key);
      return raw ? (JSON.parse(raw) as T) : null;
    } catch {
      return null;
    }
  }
  function saveLocal(key: string, value: unknown): boolean {
    try {
      localStorage.setItem('vliw-reader:' + key, JSON.stringify(value));
      return true;
    } catch {
      return false;
    }
  }

  /* ---------- 3-Mode OS-Independent Dark Theme ---------- */
  function mountThemeControl(): void {
    const modes: ThemeMode[] = ['system', 'light', 'dark'];
    const labels = ['시스템', '라이트', '다크'];
    const toggle = makeBtn('', undefined, 'reader-theme');
    const prefersDark = matchMedia('(prefers-color-scheme: dark)');
    const forcedColors = matchMedia('(forced-colors: active)');

    const saved = readLocal<ThemeMode>('theme');
    let mode: ThemeMode;
    if (saved && modes.includes(saved)) {
      mode = saved;
    } else {
      const legacy = (() => { try { return localStorage.getItem('vliw-theme'); } catch { return null; } })();
      if (legacy === 'light' || legacy === 'dark') {
        mode = legacy;
        saveLocal('theme', legacy);
      } else {
        mode = 'system';
      }
    }
    let syncingAttr = false;

    function apply(): void {
      syncingAttr = true;
      if (mode === 'light' || mode === 'dark') {
        root.setAttribute('data-theme', mode);
        try { localStorage.setItem('vliw-theme', mode); } catch { /* ignore */ }
      } else {
        root.removeAttribute('data-theme');
        try { localStorage.removeItem('vliw-theme'); } catch { /* ignore */ }
      }
      const explicitAttr = root.getAttribute('data-theme');
      const darkOn = !forcedColors.matches && (
        explicitAttr === 'dark' ||
        (explicitAttr !== 'light' && (mode === 'dark' || (mode === 'system' && prefersDark.matches)))
      );
      root.toggleAttribute('data-textbook-dark', darkOn);
      const idx = modes.indexOf(mode);
      toggle.textContent = '테마 · ' + labels[idx];
      toggle.title = '다음 테마 · ' + labels[(idx + 1) % modes.length];
      syncingAttr = false;
    }

    toggle.addEventListener('click', () => {
      mode = modes[(modes.indexOf(mode) + 1) % modes.length];
      saveLocal('theme', mode);
      apply();
    });

    prefersDark.addEventListener('change', apply);
    forcedColors.addEventListener('change', apply);
    window.addEventListener('vliw-theme-change', (event: Event) => {
      const m = (event as CustomEvent<{ mode?: string }>).detail?.mode;
      if (m === 'light' || m === 'dark' || m === 'system') {
        mode = m;
        apply();
      }
    });
    // Also react if external code/tests set data-theme directly on <html>
    new MutationObserver(() => {
      if (syncingAttr) return;
      const attr = root.getAttribute('data-theme');
      const darkOn = !forcedColors.matches && (attr === 'dark' || (attr !== 'light' && prefersDark.matches));
      root.toggleAttribute('data-textbook-dark', darkOn);
    }).observe(root, { attributes: true, attributeFilter: ['data-theme'] });

    bar.append(toggle);
    apply();
  }

  /* ---------- Command Palette (⌘K / Ctrl+K) ---------- */
  function mountCommandPalette(): void {
    const launch = makeBtn('검색 ⌘K', undefined, 'command-launch');
    launch.setAttribute('aria-keyshortcuts', 'Control+k Meta+k');
    launch.setAttribute('aria-haspopup', 'dialog');
    bar.append(launch);

    const dialog = makeEl('dialog', '', 'command-palette');
    const title = '교재 장·정의·성질·알고리즘·용어·개인 메모 검색';
    dialog.setAttribute('aria-label', title);
    const headerRow = makeEl('div', '', 'command-palette-head');
    const input = makeEl('input');
    input.type = 'search';
    input.placeholder = '장, 절, 정의 6.2, 성질, 알고리즘, 용어, 내 메모 검색…';
    input.setAttribute('aria-label', title);
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-controls', 'command-results');
    input.setAttribute('aria-expanded', 'true');
    const close = makeBtn('닫기', () => dialog.close(), 'command-close');
    headerRow.append(input, close);
    const status = makeEl('div', '', 'command-status');
    status.setAttribute('role', 'status');
    const list = makeEl('div', '', 'command-results');
    list.id = 'command-results';
    list.setAttribute('role', 'listbox');
    dialog.append(headerRow, status, list);
    document.body.append(dialog);

    const normalize = (s: string) => s.normalize().toLowerCase().replace(/\s+/g, ' ').trim();
    const kindLabels: Record<CommandIndexEntry['kind'], string> = {
      chapter: '장',
      section: '절',
      result: '정의·성질·표',
      term: '용어',
    };
    let rows: IndexedCommandRow[] | undefined;
    let current = 0;
    let previousFocus: HTMLElement | null = null;

    function selectIdx(index: number): void {
      if (!list.children.length) return;
      current = (index + list.children.length) % list.children.length;
      const active = list.children[current] as HTMLElement;
      for (const item of list.children) item.setAttribute('aria-selected', String(item === active));
      input.setAttribute('aria-activedescendant', active.id);
      active.scrollIntoView({ block: 'nearest' });
    }

    function runSearch(): void {
      const query = normalize(input.value);
      const words = query ? query.split(' ') : [];
      const found = (rows || []).filter(row => words.every(w => row.text.includes(w)));
      const rank = (row: IndexedCommandRow) =>
        (row.number && normalize(row.number) === query) || row.names.includes(query) ? 0 :
        row.names.some(n => n.startsWith(query)) ? 1 : 2;
      found.sort((a, b) => rank(a) - rank(b));
      list.replaceChildren();
      input.removeAttribute('aria-activedescendant');
      const personal = annotations?.commands(query) || [];
      const combined: ReaderAnnotationsCommand[] = [
        ...personal,
        ...found.map(row => ({
          title: `${kindLabels[row.kind]} · ${row.ko}`,
          href: row.href,
        })),
      ];
      status.textContent = combined.length ? '' : (rows ? '검색 결과가 없습니다.' : '');
      for (const row of combined.slice(0, 35)) {
        const item = makeEl('a', row.title);
        item.href = row.href || '#';
        item.id = 'command-' + list.children.length;
        item.tabIndex = -1;
        item.setAttribute('role', 'option');
        item.addEventListener('click', event => {
          dialog.close();
          if (row.open) {
            event.preventDefault();
            row.open();
          }
        });
        list.append(item);
      }
      selectIdx(0);
    }

    async function openPalette(): Promise<void> {
      if (document.querySelector('dialog[open]')) return;
      previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : launch;
      document.dispatchEvent(new Event('reader-dismiss'));
      dialog.showModal();
      input.focus();
      input.select();
      runSearch();
      if (rows) return;
      status.textContent = '색인을 불러오는 중…';
      try {
        const res = await fetch('assets/command-index.json');
        const raw = (await res.json()) as CommandIndexEntry[];
        rows = raw.map(r => {
          const names = [r.ko, r.en, r.number].filter((x): x is string => Boolean(x)).map(normalize);
          return { ...r, names, text: names.join(' ') };
        });
        runSearch();
      } catch {
        status.textContent = '색인을 불러올 수 없습니다.';
      }
    }

    launch.addEventListener('click', () => { void openPalette(); });
    dialog.addEventListener('close', () => {
      if (dialog.open) return;
      const target = previousFocus?.getClientRects().length && previousFocus !== document.body ? previousFocus : launch;
      target.focus({ preventScroll: true });
    });
    input.addEventListener('input', runSearch);
    document.addEventListener('reader-annotations-change', () => { if (dialog.open) runSearch(); });
    dialog.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (event.key === 'Escape') { dialog.close(); event.preventDefault(); return; }
      if (event.target !== input) return;
      if (event.key === 'Enter') {
        (list.children[current] as HTMLElement | undefined)?.click();
        event.preventDefault();
      } else if (event.key === 'ArrowDown') {
        selectIdx(current + 1);
        event.preventDefault();
      } else if (event.key === 'ArrowUp') {
        selectIdx(current - 1);
        event.preventDefault();
      }
    });
    document.addEventListener('keydown', event => {
      if (event.defaultPrevented || event.isComposing || !(event.metaKey || event.ctrlKey) ||
          event.key.toLowerCase() !== 'k') return;
      const target = event.target as HTMLElement | null;
      if (target?.isContentEditable || target?.closest?.('input,textarea,select,dialog')) return;
      event.preventDefault();
      void openPalette();
    });
  }

  /* ---------- PDF Download Dropdown Menu ---------- */
  function mountPdfMenu(): void {
    const details = makeEl('details', '', 'vliw-pdf-menu');
    const summary = makeEl('summary', 'PDF ▾');
    summary.title = 'A4 인쇄용 PDF 내려받기';
    const menuList = makeEl('div', '', 'vliw-pdf-menu-list');
    for (const [filename, label] of PDF_VOLUMES) {
      const a = makeEl('a', label);
      a.href = PDF_RELEASE_BASE + filename;
      a.target = '_blank';
      a.rel = 'noopener';
      a.addEventListener('click', () => { details.open = false; });
      menuList.append(a);
    }
    details.append(summary, menuList);
    document.addEventListener('click', event => {
      if (details.open && !details.contains(event.target as Node)) details.open = false;
    });
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && details.open) details.open = false;
    });
    bar.append(details);
  }

  /* ---------- Cover Resume Chip & Right .context-lane Scrollspy ---------- */
  function formatUnitLabel(unit: string): string {
    const ch = unit.match(/^ch(\d\d)-/);
    if (ch) return Number(ch[1]) + '장';
    const ap = unit.match(/^ap([A-Z])-/);
    if (ap) return '부록 ' + ap[1];
    return unit;
  }

  function mountReadingPosition(): HTMLElement | null {
    const recentKey = 'recent:ko';
    const recent = readLocal<RecentReadingState>(recentKey);
    if (isCover && !location.hash && recent && /^(?:ch\d\d-[a-z0-9-]+|ap[A-Z]-[a-z0-9-]+)$/.test(recent.unit) && recent.sectionId) {
      const resume = makeEl('div', '', 'reader-resume');
      const unitLbl = formatUnitLabel(recent.unit);
      const secTitle = (recent.title || '').replace(/\s+/g, ' ').trim();
      const link = makeEl('a', `이어 읽기: ${secTitle ? `${unitLbl} · ${secTitle}` : unitLbl} →`, 'reader-resume-link');
      link.href = `${recent.unit}.html#${encodeURIComponent(recent.sectionId)}`;
      const dismiss = makeBtn('×', () => {
        const hadFocus = resume.contains(document.activeElement);
        resume.remove();
        try { localStorage.removeItem('vliw-reader:' + recentKey); } catch { /* ignore */ }
        if (hadFocus) bar.querySelector('button')?.focus({ preventScroll: true });
      }, 'reader-resume-dismiss');
      dismiss.title = '닫기';
      dismiss.setAttribute('aria-label', '이어 읽기 닫기');
      resume.append(link, dismiss);
      bar.after(resume);
    }

    if (!isChapter) return null;
    const headings = [...articleEl.querySelectorAll<HTMLElement>('h2[id], h3[id]')].filter(
      h => !h.closest('.reader-tools, .study, .widget, [data-widget]')
    );
    if (!headings.length) return null;

    const lane = makeEl('nav', '', 'context-lane');
    lane.setAttribute('aria-label', '이 장의 절');
    const laneHeader = makeEl('strong');
    laneHeader.append(makeEl('span', '이 장의 절'));
    const topH1 = articleEl.querySelector<HTMLElement>('h1[id]');
    if (topH1) {
      const topLink = makeEl('a', '↑ 맨 위', 'context-lane-top');
      topLink.href = '#' + topH1.id;
      topLink.title = '장 맨 위로 이동';
      topLink.setAttribute('aria-label', '장 맨 위로 이동');
      laneHeader.append(topLink);
    }
    lane.append(laneHeader);
    const links = headings.map(h => {
      const link = makeEl('a', (h.textContent || '').replace(/\s+/g, ' ').trim(), h.localName);
      link.href = '#' + h.id;
      lane.append(link);
      return link;
    });
    mainEl.append(lane);

    function syncLaneVisibility(): void {
      const visible = lane.isConnected && getComputedStyle(lane).display !== 'none';
      root.toggleAttribute('data-context-lane-visible', visible);
    }
    syncLaneVisibility();
    if (typeof ResizeObserver === 'function') {
      const obs = new ResizeObserver(syncLaneVisibility);
      obs.observe(mainEl);
      obs.observe(lane);
    }
    window.addEventListener('resize', syncLaneVisibility, { passive: true });

    let activeLink: HTMLAnchorElement | undefined;
    let frame = 0;
    let lastSaved: HTMLAnchorElement | undefined;

    function updateSpy(): void {
      frame = 0;
      const line = (document.querySelector('header.book-header')?.getBoundingClientRect().bottom || 0) + 36;
      let idx = -1;
      headings.forEach((h, i) => {
        if (h.getClientRects().length && h.getBoundingClientRect().top <= line) idx = i;
      });
      const next = links[Math.max(idx, 0)];
      if (activeLink !== next) {
        activeLink?.removeAttribute('aria-current');
        activeLink = next;
        activeLink.setAttribute('aria-current', 'location');
        lane.scrollTop = activeLink.offsetTop - lane.clientHeight / 2;
      }
      if (idx >= 0 && activeLink && activeLink !== lastSaved) {
        saveLocal(recentKey, {
          unit: unitSlug,
          sectionId: headings[idx].id,
          title: activeLink.textContent || '',
        });
        lastSaved = activeLink;
      }
    }

    function scheduleSpy(): void {
      if (!frame) frame = requestAnimationFrame(updateSpy);
    }
    window.addEventListener('scroll', scheduleSpy, { passive: true });
    window.addEventListener('resize', scheduleSpy, { passive: true });
    document.addEventListener('toggle', scheduleSpy, true);
    updateSpy();
    return lane;
  }

  /* ---------- Xref Hover Preview (#xref-preview) ---------- */
  function mountXrefPreviews(): void {
    const card = makeEl('aside', '', 'xref-preview');
    card.setAttribute('role', 'tooltip');
    card.id = 'xref-preview';
    card.hidden = true;
    document.body.append(card);

    const base = new URL('.', document.baseURI);
    let indexPromise: Promise<Record<string, XrefEntry>> | undefined;
    let activeLink: HTMLAnchorElement | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;

    function close(): void {
      clearTimeout(timer);
      activeLink?.removeAttribute('aria-describedby');
      activeLink = null;
      card.hidden = true;
    }

    function position(): void {
      if (card.hidden || !activeLink) return;
      const rect = activeLink.getBoundingClientRect();
      card.style.left = Math.max(8, Math.min(rect.left, root.clientWidth - card.offsetWidth - 8)) + 'px';
      const above = rect.top - card.offsetHeight - 6;
      card.style.top = Math.max(8, rect.bottom + card.offsetHeight + 12 < innerHeight ? rect.bottom + 6 : above) + 'px';
    }

    async function show(link: HTMLAnchorElement, relHref: string): Promise<void> {
      indexPromise ??= fetch('assets/xref-index.json').then(r => r.json() as Promise<Record<string, XrefEntry>>).catch(() => ({}));
      const entries = await indexPromise;
      if (activeLink !== link || articleEl.classList.contains('picking-passage')) return;
      let entry: XrefEntry | undefined = entries[relHref];
      if (!entry) {
        const [targetPage, hash] = relHref.split('#');
        const numMatch = (link.textContent || '').match(/(?:정의|성질|정리|보조정리|예제|알고리즘|표)\s+((?:[A-Z]\.)?\d+(?:\.\d+)+)/);
        if (numMatch) {
          const hit = Object.entries(entries).find(([k, row]) => k.startsWith(targetPage + '#') && row.number === numMatch[1]);
          if (hit) entry = hit[1];
        } else if (hash) {
          entry = entries[`${targetPage}#${hash}`];
        }
      }
      if (!entry) return;
      document.dispatchEvent(new Event('reader-dismiss'));
      activeLink = link;
      link.setAttribute('aria-describedby', card.id);
      card.replaceChildren(makeEl('strong', entry.title), makeEl('div', entry.summary));
      card.hidden = false;
      position();
    }

    function onEnter(event: Event): void {
      const target = event.target as Element | null;
      const link = target?.closest<HTMLAnchorElement>('a[href]');
      if (!link || event.defaultPrevented || articleEl.classList.contains('picking-passage') ||
          link.closest('.vliw-reader-bar, .reader-jumps, .reader-tools, .pager, .context-lane') ||
          !link.hash || !link.href.startsWith(base.href)) return;
      const rel = event instanceof MouseEvent ? (event.relatedTarget as Node | null) : null;
      if (rel && link.contains(rel)) return;
      close();
      activeLink = link;
      let href = link.href.slice(base.href.length);
      if (href.startsWith('#')) href = pageFile + href;
      timer = setTimeout(() => { void show(link, href); }, 200);
    }

    function onLeave(): void {
      clearTimeout(timer);
      if (card.hidden) close();
      else timer = setTimeout(close, 200);
    }

    articleEl.addEventListener('mouseover', onEnter);
    articleEl.addEventListener('focusin', onEnter);
    articleEl.addEventListener('mouseout', event => {
      if (activeLink?.contains(event.target as Node) && !activeLink.contains(event.relatedTarget as Node | null)) onLeave();
    });
    articleEl.addEventListener('focusout', event => { if (event.target === activeLink) close(); });
    card.addEventListener('mouseenter', () => clearTimeout(timer));
    card.addEventListener('mouseleave', onLeave);
    document.addEventListener('reader-dismiss', close);
    document.addEventListener('click', close);
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && activeLink) {
        if (!card.hidden) event.preventDefault();
        close();
      }
    });
    window.addEventListener('resize', position, { passive: true });
    window.addEventListener('scroll', position, { passive: true });
  }

  /* ---------- Glossary Term Popovers (.term-ref[data-term-id]) ---------- */
  function mountTermPopovers(): void {
    const refs = articleEl.querySelectorAll<HTMLElement>('.term-ref[data-term-id]');
    if (!refs.length) return;
    const mobileSheet = matchMedia('(max-width: 768px)');
    const pop = makeEl('div', '', 'term-popover');
    pop.id = 'term-popover';
    pop.hidden = true;
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-labelledby', 'term-popover-title');
    const title = makeEl('strong');
    title.id = 'term-popover-title';
    const closeBtn = makeBtn('×', () => closePop(true));
    closeBtn.setAttribute('aria-label', '닫기');
    const defBox = makeEl('div', '', 'term-popover-def');
    const linksRow = makeEl('div', '', 'term-popover-links');
    const firstLink = makeEl('a', '첫 등장');
    const glossaryLink = makeEl('a', '용어집에서 보기');
    linksRow.append(firstLink, glossaryLink);
    pop.append(closeBtn, title, defBox, linksRow);

    let activeRef: HTMLElement | null = null;
    let pinned = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    function position(): void {
      if (!activeRef || mobileSheet.matches || pop.hidden) return;
      const anchor = activeRef.getBoundingClientRect();
      const { width, height } = pop.getBoundingClientRect();
      const right = root.clientWidth - width - 12;
      const bottom = root.clientHeight - height - 12;
      const top = anchor.bottom + 6 <= bottom ? anchor.bottom + 6 : anchor.top - height - 6;
      pop.style.setProperty('--term-left', Math.max(12, Math.min(anchor.left, right)) + 'px');
      pop.style.setProperty('--term-top', Math.max(12, Math.min(top, bottom)) + 'px');
    }

    function closePop(restoreFocus: boolean = false): void {
      clearTimeout(timer);
      if (!activeRef) return;
      const ref = activeRef;
      activeRef = null;
      pinned = false;
      pop.hidden = true;
      ref.setAttribute('aria-expanded', 'false');
      if (restoreFocus) ref.focus({ preventScroll: true });
    }

    document.addEventListener('reader-dismiss', () => closePop());

    function openPop(ref: HTMLElement, entry: GlossaryEntry, pin: boolean): void {
      if (ref.closest('.picking-passage')) return;
      document.dispatchEvent(new Event('reader-dismiss'));
      activeRef = ref;
      pinned = pin;
      title.textContent = entry.en ? `${entry.ko} (${entry.en})` : entry.ko;
      defBox.textContent = ref.dataset.gloss || entry.meaning_ko;
      firstLink.href = entry.first_href;
      glossaryLink.href = entry.glossary_href;
      ref.setAttribute('aria-expanded', 'true');
      pop.hidden = false;
      position();
      if (pin) closeBtn.focus({ preventScroll: true });
    }

    function leave(): void {
      clearTimeout(timer);
      if (!pinned) timer = setTimeout(() => closePop(), 240);
    }

    fetch('assets/glossary-index.json')
      .then(r => r.json() as Promise<{ terms: Record<string, GlossaryEntry> }>)
      .then(({ terms }) => {
        document.body.append(pop);
        for (const ref of refs) {
          const entry = terms[ref.dataset.termId || ''];
          if (!entry) continue;
          ref.tabIndex = 0;
          ref.setAttribute('role', 'button');
          ref.setAttribute('aria-haspopup', 'dialog');
          ref.setAttribute('aria-controls', pop.id);
          ref.setAttribute('aria-expanded', 'false');
          ref.addEventListener('click', event => {
            clearTimeout(timer);
            if (event.defaultPrevented) return;
            if (activeRef === ref && pinned) closePop(true);
            else openPop(ref, entry, true);
          });
          ref.addEventListener('keydown', event => {
            if (event.defaultPrevented) return;
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              ref.click();
            }
          });
          ref.addEventListener('mouseenter', () => {
            clearTimeout(timer);
            if (!mobileSheet.matches && !pinned) timer = setTimeout(() => openPop(ref, entry, false), 220);
          });
          ref.addEventListener('mouseleave', leave);
        }
        pop.addEventListener('mouseenter', () => clearTimeout(timer));
        pop.addEventListener('mouseleave', leave);
        document.addEventListener('keydown', event => {
          if (event.key === 'Escape' && activeRef && !event.defaultPrevented) {
            event.preventDefault();
            closePop(true);
          }
        });
        document.addEventListener('click', event => {
          const t = event.target as Element | null;
          if (activeRef && !pop.contains(t) && !t?.closest('.term-ref')) closePop(false);
        });
        window.addEventListener('resize', position, { passive: true });
        window.addEventListener('scroll', position, true);
      })
      .catch(() => { /* optional enhancement */ });
  }

  /* ---------- Right-Gutter Floating Paragraph Toolbar (.passage-gutter-actions) ---------- */
  function mountGutterToolbar(): void {
    const studyPanel = document.querySelector<HTMLElement>('#reader-tools');
    if (!studyPanel) return;
    const panelEl = studyPanel;

    const gutterBar = makeEl('div', '', 'passage-gutter-actions');
    gutterBar.hidden = true;
    gutterBar.setAttribute('role', 'group');
    gutterBar.setAttribute('aria-label', '문단 빠른 도구');

    const askBtn = makeBtn('질문/정정');
    const confusedBtn = makeBtn('헷갈려요');
    const copyBtn = makeBtn('¶');
    copyBtn.title = '문단 링크 복사';
    copyBtn.setAttribute('aria-label', copyBtn.title);
    const noteBtn = makeBtn('메모', undefined, 'passage-note');
    const hint = makeEl('div', '', 'passage-gutter-hint');
    hint.setAttribute('role', 'status');

    gutterBar.append(askBtn, confusedBtn, copyBtn);
    if (annotations) gutterBar.append(noteBtn);

    const icons = [
      'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-6 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2 M8 9h8 M8 13h5',
      'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 5 2.2c-1 .8-2 1-2 2.8 M12 17v.2',
      'M10 14l4-4 M8 12l-2 2a4 4 0 0 0 6 6l3-3 M16 12l2-2a4 4 0 0 0-6-6L9 7',
      'M4 5h8 M4 5v15h15v-8 M9 15l1-4 8-8 3 3-8 8z M16 5l3 3',
    ];
    Array.from(gutterBar.querySelectorAll('button')).forEach((ctrl, i) => {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      const p = document.createElementNS(svg.namespaceURI, 'path');
      p.setAttribute('d', icons[i] || icons[0]);
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('aria-hidden', 'true');
      svg.append(p);
      ctrl.title ||= ctrl.textContent || '';
      ctrl.setAttribute('aria-label', ctrl.title);
      ctrl.prepend(svg);
    });
    gutterBar.append(hint);
    document.body.append(gutterBar);

    let activeBlock: HTMLElement | null = null;
    let hoverTimer: ReturnType<typeof setTimeout> | undefined;
    let leaveTimer: ReturnType<typeof setTimeout> | undefined;
    let confusedKey = '';

    function cancelLeave(): void {
      clearTimeout(leaveTimer);
      leaveTimer = undefined;
    }

    function hideGutter(): void {
      clearTimeout(hoverTimer);
      cancelLeave();
      gutterBar.hidden = true;
      activeBlock?.classList.remove('passage-active');
    }

    function positionGutter(): void {
      if (gutterBar.hidden || !activeBlock) return;
      const rect = activeBlock.getBoundingClientRect();
      if (rect.bottom < 0 || rect.top > innerHeight) {
        hideGutter();
        return;
      }
      const artRect = articleEl.getBoundingClientRect();
      const rightSpace = root.clientWidth - artRect.right;
      const inGutter = rightSpace >= 44;
      gutterBar.classList.toggle('in-gutter', inGutter);
      const left = inGutter
        ? Math.min(artRect.right + 8, root.clientWidth - gutterBar.offsetWidth - 6)
        : Math.max(8, artRect.right - gutterBar.offsetWidth);
      gutterBar.style.left = Math.max(8, left) + 'px';
      gutterBar.style.top = Math.max(56, Math.min(rect.top, innerHeight - gutterBar.offsetHeight - 8)) + 'px';
    }

    function showGutter(target: HTMLElement): void {
      if (!target || articleEl.classList.contains('picking-passage') || !getSelection()?.isCollapsed ||
          document.querySelector('dialog[open], .passage-actions:not([hidden]), .term-popover:not([hidden]), .xref-preview:not([hidden])')) {
        return;
      }
      cancelLeave();
      activeBlock?.classList.remove('passage-active');
      activeBlock = target;
      activeBlock.classList.add('passage-active');
      confusedKey = 'confused:ko:' + (activeBlock.id || activeBlock.dataset.passage || '');
      confusedBtn.setAttribute('aria-pressed', String(Boolean(readLocal<boolean>(confusedKey))));
      hint.textContent = '';
      gutterBar.hidden = false;
      positionGutter();
    }

    function scheduleClose(): void {
      if (leaveTimer === undefined && !gutterBar.matches(':focus-within')) {
        leaveTimer = setTimeout(hideGutter, 260);
      }
    }

    articleEl.addEventListener('pointerover', event => {
      if (event.pointerType === 'touch' || gutterBar.matches(':focus-within')) return;
      const target = (event.target as Element | null)?.closest<HTMLElement>('[data-passage][id]');
      if (!target || target.contains(event.relatedTarget as Node | null)) return;
      if (target === activeBlock && !gutterBar.hidden) {
        cancelLeave();
        return;
      }
      clearTimeout(hoverTimer);
      hoverTimer = setTimeout(() => showGutter(target), 280);
    });

    articleEl.addEventListener('pointerout', event => {
      const target = (event.target as Element | null)?.closest<HTMLElement>('[data-passage][id]');
      if (!target || target.contains(event.relatedTarget as Node | null)) return;
      clearTimeout(hoverTimer);
      if (!gutterBar.contains(event.relatedTarget as Node | null)) scheduleClose();
    });

    gutterBar.addEventListener('pointerenter', cancelLeave);
    gutterBar.addEventListener('pointerleave', event => {
      if (!activeBlock?.contains(event.relatedTarget as Node | null)) scheduleClose();
    });

    askBtn.addEventListener('click', () => {
      if (!activeBlock) return;
      const b = activeBlock;
      hideGutter();
      panelEl.dispatchEvent(new CustomEvent('passage-action', { detail: { block: b, action: 'ask' } }));
    });
    copyBtn.addEventListener('click', () => {
      if (!activeBlock) return;
      const b = activeBlock;
      hideGutter();
      panelEl.dispatchEvent(new CustomEvent('passage-action', { detail: { block: b, action: 'copy' } }));
    });
    noteBtn.addEventListener('click', () => {
      if (!activeBlock || !annotations) return;
      const b = activeBlock;
      hideGutter();
      annotations.note(b);
    });
    confusedBtn.addEventListener('click', () => {
      if (!activeBlock) return;
      const next = confusedBtn.getAttribute('aria-pressed') !== 'true';
      if (!saveLocal(confusedKey, next)) {
        hint.textContent = '저장 불가';
      } else {
        confusedBtn.setAttribute('aria-pressed', String(next));
        const term = activeBlock.querySelector<HTMLElement>('.term-ref[data-term-id]');
        if (next && term?.dataset.termId) {
          const rev = makeEl('a', '복습 · ' + (term.textContent || ''));
          rev.href = 'glossary.html#term-' + term.dataset.termId;
          hint.replaceChildren(rev);
        } else {
          hint.textContent = next ? '💬 질문 남기기' : '';
        }
      }
      positionGutter();
    });

    document.addEventListener('selectionchange', () => { if (!getSelection()?.isCollapsed) hideGutter(); });
    document.addEventListener('reader-dismiss', hideGutter);
    window.addEventListener('scroll', positionGutter, { passive: true });
    window.addEventListener('resize', positionGutter, { passive: true });
  }

  /* ---------- Mount All Controls ---------- */
  mountCommandPalette();
  mountThemeControl();
  const lane = mountReadingPosition();
  annotations?.mount(bar, lane);
  mountPdfMenu();
  mountXrefPreviews();
  mountTermPopovers();

  if (isChapter) {
    mountGutterToolbar();
    const printBtn = makeBtn('인쇄', () => window.print(), 'vliw-print-btn');
    const expandLabel = makeEl('label', '', 'vliw-print-opt');
    const expandInput = makeEl('input', '', 'print-expand');
    expandInput.type = 'checkbox';
    expandInput.checked = true;
    expandLabel.append(expandInput, '풀이·노트·참고문헌 포함');
    bar.append(printBtn, expandLabel);
  }
})();
