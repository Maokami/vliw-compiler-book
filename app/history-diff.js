export function diffBlocks(before, after) {
  if (before.length * after.length > 64e4) return null;
  const width = after.length + 1, grid = new Uint16Array((before.length + 1) * width);
  for (let i2 = before.length - 1; i2 >= 0; i2--) {
    for (let j2 = after.length - 1; j2 >= 0; j2--) {
      grid[i2 * width + j2] = before[i2] === after[j2] ? 1 + grid[(i2 + 1) * width + j2 + 1] : Math.max(grid[(i2 + 1) * width + j2], grid[i2 * width + j2 + 1]);
    }
  }
  const out = [];
  let i = 0, j = 0;
  while (i < before.length || j < after.length) {
    if (i < before.length && j < after.length && before[i] === after[j]) {
      out.push({ kind: "same", text: before[i++] });
      j++;
    } else if (i < before.length && (j === after.length || grid[(i + 1) * width + j] >= grid[i * width + j + 1])) {
      out.push({ kind: "removed", text: before[i++] });
    } else {
      out.push({ kind: "added", text: after[j++] });
    }
  }
  return out;
}
