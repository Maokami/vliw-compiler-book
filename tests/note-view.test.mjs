import test from 'node:test';
import assert from 'node:assert/strict';
import { authorHue } from '../app/note-view.js';
test('author colors are stable across threads and safe CSS hue values', () => {
  assert.equal(authorHue('reader-1'), authorHue('reader-1'));
  assert.notEqual(authorHue('reader-1'), authorHue('reader-2'));
  assert.ok(authorHue('독자') >= 0 && authorHue('독자') < 360);
});
