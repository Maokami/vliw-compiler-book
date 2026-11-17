import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';
import { SOURCE, chapters, groups, pages } from '../course/tools/chapters.mjs';

test('Node and Python tools read the list the browser builds the sidebar from', () => {
  const window = {};
  vm.runInNewContext(readFileSync(SOURCE, 'utf8'), { window, document: { addEventListener() {} } });
  const browser = JSON.parse(JSON.stringify(window.VL.CHAPTERS));
  assert.deepEqual(groups(), browser);
  const script = 'import json, sys; sys.path.insert(0, "course/tools"); import chapters as c; '
    + 'print(json.dumps([c.groups(), c.pages(), c.pages(archived=True), c.chapters()], ensure_ascii=False))';
  const python = JSON.parse(execFileSync('python3', ['-c', script], { cwd: fileURLToPath(new URL('..', import.meta.url)), encoding: 'utf8' }));
  assert.deepEqual(python, [browser, pages(), pages({ archived: true }), chapters()]);
});
