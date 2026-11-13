// W3C-style text quote + position selectors. An edited or ambiguous quote is
// shown as outdated instead of silently attaching a thread to a new sentence.
export function locate(text, anchor) {
  const q = anchor.exact;
  if (!q) return { status: 'missing' };
  if (text.slice(anchor.start, anchor.end) === q &&
      text.slice(Math.max(0, anchor.start - anchor.prefix.length), anchor.start) === anchor.prefix &&
      text.slice(anchor.end, anchor.end + anchor.suffix.length) === anchor.suffix) {
    return { status: 'exact', start: anchor.start, end: anchor.end };
  }
  const hits = [];
  let at = -1;
  while ((at = text.indexOf(q, at + 1)) !== -1) {
    const before = text.slice(Math.max(0, at - anchor.prefix.length), at);
    const after = text.slice(at + q.length, at + q.length + anchor.suffix.length);
    hits.push({ start: at, end: at + q.length,
      score: Number(before === anchor.prefix) + Number(after === anchor.suffix) });
  }
  if (hits.length === 1) return { status: 'moved', ...hits[0] };
  hits.sort((a, b) => b.score - a.score);
  if (hits[0]?.score > (hits[1]?.score ?? -1)) return { status: 'moved', ...hits[0] };
  return { status: hits.length ? 'ambiguous' : 'missing' };
}

export function quote(text, start, end, section = '') {
  return { exact: text.slice(start, end), prefix: text.slice(Math.max(0, start - 48), start),
    suffix: text.slice(end, end + 48), start, end, section };
}
