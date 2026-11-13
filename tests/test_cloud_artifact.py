"""Bounded cloud inbox tests: fake GitHub objects, no credentials or remote writes."""
import base64
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import cloud_artifact as cloud

BASE, COMMIT, TREE, INBOX_TREE = 'a' * 40, 'b' * 40, 'c' * 40, 'd' * 40


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'course').mkdir()
        (self.root / '.sync').mkdir()
        self.files = {f'ch{i:02d}-' + ('contract' if i == 3 else 'test') + '.html':
                      '<article><p>first</p>\n<p>middle</p>\n<p>last</p></article>' for i in range(1, 14)}
        self.active = 'ch03-contract.html'
        for name, body in self.files.items():
            (self.root / 'course' / name).write_text('<head>trusted wrapper</head>' + body + '<script src="assets/course.js"></script>')
        self.baseline = {'sha256': 'old-export', 'files': self.files}
        (self.root / cloud.BASELINE).write_bytes(cloud.encode(self.baseline))
        self.raw = self.export(self.files)
        self.identity = self.identity_for(self.raw)

    def export(self, files):
        return ''.join('<template id="template-' + n + '">' + body + '</template>' for n, body in files.items()).encode()

    def identity_for(self, raw):
        return {'commit': COMMIT, 'path': 'inbox/원래 이름.html', 'blob': git_blob(raw), 'sha256': cloud.digest(raw)}

    def plan(self, files=None):
        raw = self.export(files) if files is not None else self.raw
        return cloud.plan(self.root, raw, self.identity_for(raw), BASE)

    def graph(self, raw=None):
        raw = raw if raw is not None else self.raw
        blob = git_blob(raw)
        name = 'inbox/원래 이름.html'
        return {'/git/ref/heads/artifact-inbox': {'object': {'sha': COMMIT}},
                '/commits/' + COMMIT + '?per_page=2': {'sha': COMMIT, 'parents': [{'sha': BASE}],
                    'commit': {'tree': {'sha': TREE}}, 'files': [{'filename': name, 'status': 'added', 'sha': blob}]},
                '/git/trees/' + TREE: {'sha': TREE, 'truncated': False, 'tree': [{'path': 'inbox', 'type': 'tree', 'mode': '040000', 'sha': INBOX_TREE}]},
                '/git/trees/' + INBOX_TREE: {'sha': INBOX_TREE, 'truncated': False, 'tree': [
                    {'path': '원래 이름.html', 'type': 'blob', 'mode': '100644', 'sha': blob, 'size': len(raw)}]},
                '/git/blobs/' + blob: {'sha': blob, 'encoding': 'base64', 'size': len(raw), 'content': base64.b64encode(raw).decode()}}

    def test_one_unicode_named_regular_blob_is_verified_without_checkout(self):
        graph = self.graph()
        with patch.object(cloud, 'api', side_effect=lambda path: graph[path]) as api:
            identity, raw = cloud.input_blob()
        self.assertEqual(identity, self.identity)
        self.assertEqual(raw, self.raw)
        self.assertEqual(len(api.call_args_list), 5)

    def test_metadata_coverage_paths_modes_sizes_and_checksums_fail_closed(self):
        source = self.graph()
        commit = '/commits/' + COMMIT + '?per_page=2'
        inbox = '/git/trees/' + INBOX_TREE
        blob = '/git/blobs/' + git_blob(self.raw)
        cases = [lambda g: g[commit]['files'].append({'filename': '.github/workflows/evil.yml'}),
                 lambda g: g[commit]['files'][0].update(filename='inbox/../evil.html'),
                 lambda g: g[commit]['files'][0].update(filename='other/book.html'),
                 lambda g: g[commit]['files'][0].update(status='removed'),
                 lambda g: g[commit]['files'][0].update(previous_filename='other.html'),
                 lambda g: g[commit]['parents'].append({'sha': TREE}),
                 lambda g: g[inbox]['tree'][0].update(mode='120000'),
                 lambda g: g[inbox]['tree'][0].update(mode='100755'),
                 lambda g: g[inbox].update(truncated=True),
                 lambda g: g['/git/trees/' + TREE].update(truncated=True),
                 lambda g: g['/git/trees/' + TREE]['tree'][0].update(mode='120000'),
                 lambda g: g[commit]['files'][0].update(sha='e' * 40),
                 lambda g: g[inbox]['tree'][0].update(size=cloud.MAX_BYTES + 1),
                 lambda g: g[blob].update(size=1),
                 lambda g: g[blob].update(content=base64.b64encode(b'wrong content').decode()),
                 lambda g: g[blob].update(content=base64.b64encode(self.raw.replace(b'first', b'WRONG', 1)).decode())]
        for mutate in cases:
            graph = copy.deepcopy(source)
            mutate(graph)
            with patch.object(cloud, 'api', side_effect=lambda path: graph[path]):
                with self.assertRaises(ValueError):
                    cloud.input_blob()

    def test_missing_branch_and_readme_only_are_idle(self):
        with patch.object(cloud, 'api', side_effect=HTTPError('url', 404, 'missing', {}, None)):
            self.assertIsNone(cloud.input_blob())
        graph = self.graph()
        graph['/commits/' + COMMIT + '?per_page=2']['files'] = [{'filename': 'README.md'}]
        with patch.object(cloud, 'api', side_effect=lambda path: graph[path]):
            self.assertIsNone(cloud.input_blob())

    def test_prose_merge_preserves_wrapper_and_tracks_exact_incoming_base(self):
        current = self.root / 'course' / self.active
        current.write_text(current.read_text().replace('first', 'first locally edited'))
        incoming = dict(self.files)
        incoming[self.active] = incoming[self.active].replace('last', 'last from Artifact')
        summary, updates = self.plan(incoming)
        self.assertEqual(summary['status'], 'clean')
        result = updates['course/' + self.active].decode()
        self.assertIn('first locally edited', result)
        self.assertIn('last from Artifact', result)
        self.assertIn('trusted wrapper', result)
        self.assertIn('script src=', result)
        recorded = json.loads(updates[cloud.BASELINE])
        self.assertEqual(recorded['files'][self.active], incoming[self.active])
        self.assertNotIn('first locally edited', recorded['files'][self.active])
        self.assertNotIn('last from Artifact', current.read_text())  # pure plan

    def test_same_article_or_outer_wrapper_only_still_records_shared_base_and_receipt(self):
        summary, updates = self.plan()
        self.assertEqual(summary['changed'], [])
        self.assertEqual(set(updates), {cloud.BASELINE, cloud.RECEIPT})
        (self.root / cloud.RECEIPT).write_bytes(cloud.encode(self.identity))
        self.assertEqual(self.plan()[0]['status'], 'duplicate')
        self.assertEqual(self.plan()[1], {})

    def test_assets_markup_and_unsafe_active_content_are_review_only(self):
        variants = [self.files[self.active].replace('<p>first', '<p onclick="evil()">first'),
                    self.files[self.active].replace('first', '<script>evil()</script>'),
                    self.files[self.active].replace('first', '<img src=x onerror=evil()>'),
                    self.files[self.active].replace('first', '<a href="javascript:evil()">link</a>'),
                    self.files[self.active].replace('first', '<svg><animate attributeName="href" to="javascript:evil()"/></svg>'),
                    self.files[self.active].replace('<p>first', '<p style="color:red">first'),
                    self.files[self.active].replace('first', '<!-- different comment -->first')]
        for variant in variants:
            files = dict(self.files, **{self.active: variant})
            summary, updates = self.plan(files)
            self.assertEqual(summary['status'], 'conflict')
            self.assertIn('markup-review:' + self.active, summary['conflicts'])
            self.assertTrue(all(name.startswith('.sync/artifact-reviews/') for name in updates))
            self.assertTrue(any(name.endswith('incoming.html.txt') for name in updates))
        raw = self.raw + b'<script data-source="engine-core.js">new JS</script>'
        summary, updates = cloud.plan(self.root, raw, self.identity_for(raw), BASE)
        self.assertIn('asset-review:assets/engine-core.js', summary['conflicts'])
        self.assertNotIn(cloud.BASELINE, updates)

    def test_deleted_new_retired_and_three_way_conflicts_never_change_course(self):
        variants = []
        missing = dict(self.files); del missing['ch01-test.html']; variants.append((missing, 'deleted:ch01-test.html'))
        variants.append((dict(self.files, **{'ch99-new.html': '<article>new</article>'}), 'ch99-new.html'))
        variants.append((dict(self.files, **{'14-lab.html': '<article>retired changed</article>'}), 'retired:14-lab.html'))
        for files, conflict in variants:
            summary, updates = self.plan(files)
            self.assertIn(conflict, summary['conflicts'])
            self.assertFalse(any(name.startswith('course/') for name in updates))
        current = self.root / 'course' / self.active
        current.write_text(current.read_text().replace('first', 'mine'))
        files = dict(self.files, **{self.active: self.files[self.active].replace('first', 'theirs')})
        summary, updates = self.plan(files)
        self.assertIn(self.active, summary['conflicts'])
        self.assertNotIn('<<<<<<<', current.read_text())
        self.assertNotIn(cloud.BASELINE, updates)

    def test_malformed_native_export_becomes_inert_review(self):
        raw = b'<html><script>never execute</script></html>'
        summary, updates = cloud.plan(self.root, raw, self.identity_for(raw), BASE)
        self.assertEqual(summary['conflicts'], ['invalid-native-export'])
        self.assertEqual(len(updates), 2)

    def test_input_head_advance_and_manifest_fingerprint_tamper_are_rejected(self):
        with patch.object(cloud, 'ref', return_value='e' * 40):
            with self.assertRaisesRegex(ValueError, 'Inbox advanced'):
                cloud.input_blob(COMMIT)
        out = self.root / 'build/cloud-artifact'; out.mkdir(parents=True)
        (out / 'input.json').write_bytes(cloud.encode(self.identity))
        with patch.object(cloud, 'OUT', out), patch.object(cloud, 'ROOT', self.root), \
                patch.object(cloud, 'input_blob', return_value=(self.identity, self.raw)):
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                cloud.recompute(BASE, '0' * 64)

    def test_duplicate_assets_and_existing_review_branch_do_not_apply_or_duplicate(self):
        raw = self.raw + b'<script data-source="engine-core.js">first</script><script data-source="engine-core.js">second</script>'
        summary, updates = cloud.plan(self.root, raw, self.identity_for(raw), BASE)
        self.assertEqual(summary['conflicts'], ['invalid-native-export'])
        self.assertFalse(any(name.startswith('course/') for name in updates))
        summary, updates = self.plan()
        with patch.object(cloud, 'ref', return_value=BASE), \
                patch.object(cloud, 'recompute', return_value=(summary, updates)), \
                patch.object(cloud, 'branch_exists', return_value=True), patch.object(cloud, 'api') as api, \
                patch.dict(os.environ, {'CANDIDATE_PASSED': 'true'}):
            cloud.write_draft(BASE, cloud.fingerprint(summary, updates))
            api.assert_not_called()

    def test_writer_stale_main_performs_no_mutations(self):
        with patch.object(cloud, 'ref', return_value='e' * 40), patch.object(cloud, 'api') as api:
            with self.assertRaisesRegex(ValueError, 'main advanced'):
                cloud.write_draft(BASE, '0' * 64)
            api.assert_not_called()

    def test_writer_clean_and_failed_checks_create_only_expected_draft_tree(self):
        files = dict(self.files, **{self.active: self.files[self.active].replace('last', 'updated last')})
        raw = self.export(files)
        identity = self.identity_for(raw)
        summary, updates = cloud.plan(self.root, raw, identity, BASE)
        expected = cloud.fingerprint(summary, updates)
        for passed in ('true', 'false'):
            calls = []
            def api(path, data=None):
                calls.append((path, data))
                if path == '/git/commits/' + BASE:
                    return {'sha': BASE, 'tree': {'sha': TREE}}
                if path == '/pulls':
                    return {'html_url': 'https://github.com/owner/repo/pull/1'}
                return {'sha': 'f' * 40}
            with patch.object(cloud, 'recompute', return_value=(summary, updates)), \
                    patch.object(cloud, 'input_blob', return_value=(identity, raw)), \
                    patch.object(cloud, 'ref', side_effect=lambda name: BASE if name == 'main' else COMMIT), \
                    patch.object(cloud, 'branch_exists', return_value=False), patch.object(cloud, 'api', side_effect=api), \
                    patch.dict(os.environ, {'CANDIDATE_PASSED': passed, 'GITHUB_RUN_ID': '123'}):
                cloud.write_draft(BASE, expected)
            tree = next(data['tree'] for path, data in calls if path == '/git/trees')
            paths = {entry['path'] for entry in tree}
            if passed == 'true':
                self.assertEqual(paths, {'course/' + self.active, cloud.BASELINE, cloud.RECEIPT})
            else:
                self.assertTrue(all(path.startswith('.sync/artifact-reviews/') for path in paths))
            pr = next(data for path, data in calls if path == '/pulls')
            self.assertTrue(pr['draft'])
            self.assertEqual(pr['base'], 'main')
            self.assertIn('Approve workflows to run', pr['body'])
            self.assertFalse(any(path.endswith('/merge') for path, _ in calls))


if __name__ == '__main__':
    unittest.main()
