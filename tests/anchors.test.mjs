import test from 'node:test';
import assert from 'node:assert/strict';
import { locate, quote } from '../app/anchors.js';
test('quotes survive inserted text, while edited and ambiguous text is flagged', () => {
  const text = '앞 문장. 곱셈 결과를 읽는다. 뒤 문장.';
  const a = quote(text, 6, 16, 'latency');
  assert.equal(locate(text, a).status, 'exact');
  assert.equal(locate('새 설명. ' + text, a).status, 'moved');
  assert.equal(locate(text.replace(a.exact, '고친 설명'), a).status, 'missing');
  assert.equal(locate('값 값', { exact: '값', prefix: 'x', suffix: 'y', start: 99, end: 100 }).status, 'ambiguous');
});
