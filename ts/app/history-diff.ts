// Compare paragraph-sized text, keeping code, tables and captions as readable
// units. Content is displayed with textContent, never injected as HTML.
export interface DiffPart {
  kind: 'same' | 'removed' | 'added';
  text: string;
}

export function diffBlocks(before: string[], after: string[]): DiffPart[] | null {
  if (before.length * after.length > 640000) return null;
  const width = after.length + 1, grid = new Uint16Array((before.length + 1) * width);
  for (let i = before.length - 1; i >= 0; i--) {
    for (let j = after.length - 1; j >= 0; j--) {
      grid[i * width + j] = before[i] === after[j]
        ? 1 + grid[(i + 1) * width + j + 1]
        : Math.max(grid[(i + 1) * width + j], grid[i * width + j + 1]);
    }
  }
  const out: DiffPart[] = [];
  let i = 0, j = 0;
  while (i < before.length || j < after.length) {
    if (i < before.length && j < after.length && before[i] === after[j]) {
      out.push({ kind: 'same', text: before[i++] });
      j++;
    } else if (i < before.length && (j === after.length || grid[(i + 1) * width + j] >= grid[i * width + j + 1])) {
      out.push({ kind: 'removed', text: before[i++] });
    } else {
      out.push({ kind: 'added', text: after[j++] });
    }
  }
  return out;
}
