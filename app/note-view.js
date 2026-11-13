export function authorHue(id) {
  let h = 2166136261;
  for (const c of id || 'reader') h = Math.imul(h ^ c.codePointAt(0), 16777619);
  return (h >>> 0) % 360;
}
export function rangeAt(root, start, end) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node, offset = 0, a, b;
  while ((node = walker.nextNode())) {
    if (!a && start < offset + node.length) a = [node, start - offset];
    if (end <= offset + node.length) { b = [node, end - offset]; break; }
    offset += node.length;
  }
  if (!a || !b) return null;
  const range = document.createRange(); range.setStart(...a); range.setEnd(...b); return range;
}
export function sectionFor(article, node) {
  let id = '';
  for (const heading of article.querySelectorAll('h2[id]')) {
    if (heading === node || heading.contains(node) || heading.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) id = heading.id;
  }
  return id;
}
