export function authorHue(id: string | null | undefined): string {
  let h = 2166136261;
  for (const c of id || 'reader') h = Math.imul(h ^ (c.codePointAt(0) ?? 0), 16777619);
  return String((h >>> 0) % 360);
}

export function rangeAt(root: Node, start: number, end: number): Range | null {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node: Node | null;
  let offset = 0;
  let a: [Text, number] | undefined;
  let b: [Text, number] | undefined;
  while ((node = walker.nextNode())) {
    const textNode = node as Text;
    if (!a && start < offset + textNode.length) a = [textNode, start - offset];
    if (end <= offset + textNode.length) { b = [textNode, end - offset]; break; }
    offset += textNode.length;
  }
  if (!a || !b) return null;
  const range = document.createRange();
  range.setStart(...a);
  range.setEnd(...b);
  return range;
}

export function sectionFor(article: Element, node: Node): string {
  let id = '';
  for (const heading of article.querySelectorAll('h2[id]')) {
    if (heading === node || heading.contains(node) || (heading.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)) {
      id = heading.id;
    }
  }
  return id;
}
