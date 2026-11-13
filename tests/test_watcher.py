import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import watch_artifact
import artifact_sync


class WatchTests(unittest.TestCase):
    def fixture(self, root):
        (root / '.sync').mkdir(); (root / 'course').mkdir()
        files = {}
        for i in range(1, 13):
            name = f'ch{i:02d}-' + ('contract' if i == 3 else 'test') + '.html'
            files[name] = '<article><p>base</p></article>'
            (root / 'course' / name).write_text(files[name])
        (root / '.sync/artifact-base.json').write_text(json.dumps({'sha256': 'baseline', 'files': files}))
        return files

    def test_clean_import_keeps_originals_for_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); files = self.fixture(root)
            incoming = dict(files); incoming['ch03-contract.html'] = '<article><p>new</p></article>'
            export = root / 'export.html'; export.write_text(''.join('<template id="template-' + n + '">' + body + '</template>' for n, body in incoming.items()))
            originals, digest = watch_artifact.import_export(export, root)
            self.assertEqual((root / 'course/ch03-contract.html').read_text(), incoming['ch03-contract.html'])
            self.assertEqual(originals[root / 'course/ch03-contract.html'], files['ch03-contract.html'].encode())
            self.assertEqual(len(digest), 64)

    def test_conflict_never_overwrites_current_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); files = self.fixture(root)
            current = root / 'course/ch03-contract.html'; current.write_text('<article><p>local edit</p></article>')
            files['ch03-contract.html'] = '<article><p>artifact edit</p></article>'
            export = root / 'export.html'; export.write_text(''.join('<template id="template-' + n + '">' + body + '</template>' for n, body in files.items()))
            with self.assertRaises(ValueError): watch_artifact.import_export(export, root)
            self.assertEqual(current.read_text(), '<article><p>local edit</p></article>')
