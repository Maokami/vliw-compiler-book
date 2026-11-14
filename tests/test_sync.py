import importlib.util
import contextlib
import io
import json
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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


class RetiredPageTests(unittest.TestCase):
    RETIRED = ('14-lab.html', 'apD-code.html')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'course').mkdir()
        (self.root / '.sync').mkdir()
        self.files = {f'ch{i:02d}-' + ('contract' if i == 3 else 'test') + '.html':
                      '<article><p>base</p></article>' for i in range(1, 13)}
        self.active = 'ch03-contract.html'
        for name, article in self.files.items():
            (self.root / 'course' / name).write_text('<head>website</head>' + article)

    def export(self, files, extra=''):
        path = self.root / 'export.html'
        path.write_text(''.join('<template id="template-' + name + '">' + body + '</template>'
                                for name, body in files.items()) + extra)
        return path

    def test_extract_accepts_only_exact_known_retired_names(self):
        files = dict(self.files, **{name: '<article>old companion</article>' for name in self.RETIRED})
        self.assertEqual(sync.extract(self.export(files))['files'], files)

    def test_reference_page_needs_review_before_ordinary_prose_updates(self):
        files = dict(self.files, **{'glossary.html': '<article><p>one</p></article>'})
        incoming = sync.extract(self.export(files))
        changes, conflicts = sync.prepare(self.root, {'files': self.files}, incoming)
        self.assertEqual(changes, {})
        self.assertEqual(conflicts, ['glossary.html'])
        (self.root / 'course/glossary.html').write_text('<head>website</head>' + files['glossary.html'])
        revised = dict(files, **{'glossary.html': '<article><p>two</p></article>'})
        changes, conflicts = sync.prepare(self.root, {'files': files}, sync.extract(self.export(revised)))
        self.assertEqual(conflicts, [])
        self.assertEqual(changes['glossary.html'][1], '<head>website</head><article><p>two</p></article>')

    def test_extract_preserves_unknown_path_and_duplicate_rejection(self):
        for name in ('15-lab.html', '14-other.html', 'glossary-copy.html', '../14-lab.html', 'nested/14-lab.html',
                     self.active, *self.RETIRED):
            with self.subTest(name=name):
                files = dict(self.files, **{retired: '<article>old</article>' for retired in self.RETIRED})
                extra = '<template id="template-' + name + '"><article>extra</article></template>'
                with self.assertRaisesRegex(ValueError, 'Unexpected or duplicate page'):
                    sync.extract(self.export(files, extra))

    def test_unchanged_retired_pages_are_ignored_without_resurrection(self):
        old = dict(self.files, **{name: '<article>old companion</article>' for name in self.RETIRED})
        incoming = dict(old, **{self.active: '<article><p>new active text</p></article>'})
        changes, conflicts = sync.prepare(self.root, {'files': old}, {'files': incoming})
        self.assertEqual(conflicts, [])
        self.assertEqual(set(changes), {self.active})
        for name in self.RETIRED:
            self.assertFalse((self.root / 'course' / name).exists())

    def test_changed_or_unbased_retired_pages_require_manual_review(self):
        for name in self.RETIRED:
            for has_base in (True, False):
                with self.subTest(name=name, has_base=has_base):
                    baseline = {name: '<article>old companion</article>'} if has_base else {}
                    incoming = {name: '<article>edited companion</article>'}
                    changes, conflicts = sync.prepare(self.root, {'files': baseline}, {'files': incoming})
                    self.assertEqual(changes, {})
                    self.assertEqual(conflicts, ['retired:' + name])
                    self.assertFalse((self.root / 'course' / name).exists())

    def test_retired_pages_missing_from_new_export_are_not_deletions(self):
        old = dict(self.files, **{name: '<article>old companion</article>' for name in self.RETIRED})
        self.assertEqual(sync.prepare(self.root, {'files': old}, {'files': self.files}), ({}, []))
        missing_active = dict(self.files)
        del missing_active[self.active]
        self.assertEqual(sync.prepare(self.root, {'files': old}, {'files': missing_active}),
                         ({}, ['deleted:' + self.active]))

    def test_retired_page_conflict_blocks_all_apply_and_resolved_bypass(self):
        baseline = {'sha256': 'shared-base', 'files': dict(self.files, **{
            name: '<article>old companion</article>' for name in self.RETIRED})}
        incoming = dict(baseline['files'])
        incoming[self.active] = '<article><p>new active text</p></article>'
        incoming['14-lab.html'] = '<article>edited companion</article>'
        source = self.export(incoming)
        state = self.root / '.sync/artifact-base.json'
        state.write_text(json.dumps(baseline))
        original_state = state.read_bytes()
        original_active = (self.root / 'course' / self.active).read_bytes()
        resolved = self.root / 'resolved'
        resolved.mkdir()
        (resolved / '14-lab.html').write_text('<article>manually edited companion</article>')
        for options in ([], ['--resolved', str(resolved)]):
            with self.subTest(options=options), patch.object(sync, 'ROOT', self.root), \
                    patch.object(sys, 'argv', ['artifact_sync.py', str(source), '--apply', *options]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(sync.main(), 1)
            self.assertEqual(state.read_bytes(), original_state)
            self.assertEqual((self.root / 'course' / self.active).read_bytes(), original_active)
            self.assertFalse((self.root / 'course/14-lab.html').exists())
            report = json.loads((self.root / 'build/import-review/report.json').read_text())
            self.assertEqual(report['conflicts'], ['retired:14-lab.html'])
            self.assertEqual(report['changed'], [self.active])
            self.assertFalse(report['applied'])
