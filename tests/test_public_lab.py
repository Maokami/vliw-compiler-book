"""The approved Hexagon lab is published as text; unrelated downloads stay private."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('prepare_lab_content', Path(__file__).resolve().parents[1] / 'tools/prepare_content.py')
content = importlib.util.module_from_spec(spec)
spec.loader.exec_module(content)


class PublicLabTests(unittest.TestCase):
    def test_only_scoped_text_is_served_and_versions_with_the_book(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            files = {
                'course/index.html': '<title>Book</title><article>Text</article></head>',
                'course/labs/hexagon21/axpy.c': 'void example(void) {}\n',
                'course/labs/hexagon21/run.py': 'print("reproduce")\n',
                'course/labs/hexagon21/observed/report.json': '{}\n',
                'course/labs/hexagon21/observed/normal.s': 'nop\n',
                'course/labs/hexagon21/observed/allocated.mir': 'body: |\n',
                'course/labs/hexagon21/observed/axpy.ll': '; IR\n',
                'course/labs/hexagon21/observed/normal.yaml': 'Pass: pipeliner\n',
                'course/labs/other/private.c': 'not approved\n',
                'course/labs/hexagon21/object.o': 'not text input\n',
                'course/old_implementation.py': 'retired\n',
                'course/tests/test_private.js': 'not public\n',
            }
            for name, source in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            (root / 'public').mkdir()
            with patch.object(content, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()):
                content.main()
                assets = json.loads((root / 'build/assets.json').read_text())
                first = json.loads((root / 'build/corpus.json').read_text())['revision']
                expected = {'/' + name for name in files if name.startswith('course/labs/hexagon21/') and not name.endswith('.o')}
                self.assertEqual(set(assets), expected | {'/course/index.html'})
                self.assertEqual(assets['/course/labs/hexagon21/axpy.c'], files['course/labs/hexagon21/axpy.c'])
                (root / 'course/labs/hexagon21/axpy.c').write_text('void revised(void) {}\n')
                content.main()
                second = json.loads((root / 'build/corpus.json').read_text())['revision']
                self.assertNotEqual(first, second)


if __name__ == '__main__':
    unittest.main()
