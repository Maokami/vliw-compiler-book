import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('sync', Path(__file__).resolve().parents[1] / 'tools/artifact_sync.py')
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class MergeTests(unittest.TestCase):
    def test_independent_edits_survive(self):
        result, conflict = sync.merge('first edited\nmiddle\nlast\n', 'first\nmiddle\nlast\n', 'first\nmiddle\nlast edited\n')
        self.assertFalse(conflict)
        self.assertIn('first edited', result)
        self.assertIn('last edited', result)

    def test_shared_edit_is_a_conflict(self):
        result, conflict = sync.merge('mine\n', 'base\n', 'theirs\n')
        self.assertTrue(conflict)
        self.assertIn('<<<<<<<', result)

    def test_import_preserves_page_wrapper_and_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / 'course').mkdir()
            path = root / 'course/ch03-contract.html'
            path.write_text('<head>website</head><article>base</article><script src="assets/course.js"></script>')
            before = path.read_bytes()
            changes, conflicts = sync.prepare(root, {'files': {'ch03-contract.html': '<article>base</article>'}}, {'files': {'ch03-contract.html': '<article>new</article>'}})
            self.assertEqual(conflicts, [])
            self.assertIn('<head>website</head>', changes['ch03-contract.html'][1])
            self.assertIn('script src=', changes['ch03-contract.html'][1])
            self.assertEqual(before, path.read_bytes())

    def test_adapted_navigation_is_never_silently_imported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / 'course/assets').mkdir(parents=True)
            (root / 'course/assets/course.js').write_text('website')
            changes, conflicts = sync.prepare(root, {'files': {'assets/course.js': 'artifact-old'}}, {'files': {'assets/course.js': 'artifact-new'}})
            self.assertEqual(changes, {})
            self.assertEqual(conflicts, ['assets/course.js'])
