// W3C-style text quote + position selectors. An edited or ambiguous quote is
// shown as outdated instead of silently attaching a thread to a new sentence.
export interface TextAnchor {
  exact: string;
  prefix: string;
  suffix: string;
  start: number;
  end: number;
  section: string;
}

export type LocateResult =
  | { status: 'exact'; start: number; end: number }
  | { status: 'moved'; start: number; end: number; score: number }
  | { status: 'ambiguous' }
  | { status: 'missing' };

export function locate(text: string, anchor: TextAnchor): LocateResult {
  const q = anchor.exact;
  if (!q) return { status: 'missing' };
  if (text.slice(anchor.start, anchor.end) === q &&
      text.slice(Math.max(0, anchor.start - anchor.prefix.length), anchor.start) === anchor.prefix &&
      text.slice(anchor.end, anchor.end + anchor.suffix.length) === anchor.suffix) {
    return { status: 'exact', start: anchor.start, end: anchor.end };
  }
  const hits: Array<{ start: number; end: number; score: number }> = [];
  let at = -1;
  while ((at = text.indexOf(q, at + 1)) !== -1) {
    const before = text.slice(Math.max(0, at - anchor.prefix.length), at);
    const after = text.slice(at + q.length, at + q.length + anchor.suffix.length);
    hits.push({
      start: at,
      end: at + q.length,
      score: Number(before === anchor.prefix) + Number(after === anchor.suffix),
    });
  }
  if (hits.length === 1) return { status: 'moved', ...hits[0] };
  hits.sort((a, b) => b.score - a.score);
  if (hits[0] && hits[0].score > (hits[1]?.score ?? -1)) return { status: 'moved', ...hits[0] };
  return { status: hits.length ? 'ambiguous' : 'missing' };
}

export function quote(text: string, start: number, end: number, section: string = ''): TextAnchor {
  return {
    exact: text.slice(start, end),
    prefix: text.slice(Math.max(0, start - 48), start),
    suffix: text.slice(end, end + 48),
    start,
    end,
    section,
  };
}
