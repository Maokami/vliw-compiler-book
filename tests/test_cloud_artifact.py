"""Bounded cloud inbox tests: fake GitHub objects, no credentials or remote writes."""
import base64
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from itertools import combinations, product
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
import cloud_artifact as cloud

BASE, COMMIT, TREE, INBOX_TREE = 'a' * 40, 'b' * 40, 'c' * 40, 'd' * 40
COMMIT_PATH = '/commits/' + COMMIT
SIGNAL_PATH = '.github/workflows/artifact-inbox-signal.yml'
SIGNAL_SOURCE = TOOLS / 'artifact-inbox-signal.yml'
IMPORT_WORKFLOW = TOOLS.parent / '.github/workflows/artifact-import.yml'


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def mock_api(graph):
    def get(path):
        request = urlsplit(path)
        response = graph[request.path]
        if request.path == COMMIT_PATH:
            size = int(parse_qs(request.query)['per_page'][0])
            ordered = sorted(response['files'], key=lambda item: item['filename'])
            return dict(response, files=ordered[:size])
        return response

    return patch.object(cloud, 'api', side_effect=get)


def classify_before_signal(files, parents):
    if len(files) != 1:
        return 'reject'
    name, status = files[0]
    if name in ('README.md', 'inbox/README.md'):
        return 'idle'
    if (parents == 1 and re.fullmatch(r'inbox/[^/]+\.html', name, re.IGNORECASE)
            and status in ('added', 'modified')):
        return 'upload'
    return 'reject'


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
                COMMIT_PATH: {'sha': COMMIT, 'parents': [{'sha': BASE}],
                    'commit': {'tree': {'sha': TREE}}, 'files': [{'filename': name, 'status': 'added', 'sha': blob}]},
                '/git/trees/' + TREE: {'sha': TREE, 'truncated': False, 'tree': [{'path': 'inbox', 'type': 'tree', 'mode': '040000', 'sha': INBOX_TREE}]},
                '/git/trees/' + INBOX_TREE: {'sha': INBOX_TREE, 'truncated': False, 'tree': [
                    {'path': '원래 이름.html', 'type': 'blob', 'mode': '100644', 'sha': blob, 'size': len(raw)}]},
                '/git/blobs/' + blob: {'sha': blob, 'encoding': 'base64', 'size': len(raw), 'content': base64.b64encode(raw).decode()}}

    def test_one_unicode_named_regular_blob_is_verified_without_checkout(self):
        graph = self.graph()
        with mock_api(graph) as api:
            identity, raw = cloud.input_blob()
        self.assertEqual(identity, self.identity)
        self.assertEqual(raw, self.raw)
        self.assertEqual(len(api.call_args_list), 5)

    def test_metadata_coverage_paths_modes_sizes_and_checksums_fail_closed(self):
        source = self.graph()
        commit = COMMIT_PATH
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
            with mock_api(graph), self.assertRaises(ValueError):
                cloud.input_blob()

    def test_missing_branch_and_readme_only_are_idle(self):
        with patch.object(cloud, 'api', side_effect=HTTPError('url', 404, 'missing', {}, None)):
            self.assertIsNone(cloud.input_blob())
        graph = self.graph()
        graph[COMMIT_PATH]['files'] = [{'filename': 'README.md'}]
        with mock_api(graph):
            self.assertIsNone(cloud.input_blob())

    def test_signal_install_reports_idle_at_stage(self):
        graph = self.graph()
        graph['/git/ref/heads/main'] = {'object': {'sha': BASE}}
        graph[COMMIT_PATH]['files'] = [
            {'filename': SIGNAL_PATH, 'status': 'added', 'sha': git_blob(SIGNAL_SOURCE.read_bytes())},
        ]
        with mock_api(graph), patch.object(cloud, 'outputs') as outputs:
            cloud.stage(BASE)
        outputs.assert_called_once_with(status='idle')

    def test_html_after_infra_entries_is_rejected(self):
        graph = self.graph()
        signal_blob = git_blob(SIGNAL_SOURCE.read_bytes())
        cases = [
            (SIGNAL_PATH, 'README.md', 'inbox/x.html'),
            ('README.md', 'inbox/README.md', 'inbox/x.html'),
            (SIGNAL_PATH, 'inbox/README.md', 'inbox/y.html'),
        ]
        with mock_api(graph):
            for paths in cases:
                with self.subTest(paths=paths):
                    graph[COMMIT_PATH]['files'] = [
                        {'filename': name, 'status': 'added', 'sha': signal_blob}
                        for name in reversed(paths)
                    ]
                    with self.assertRaisesRegex(cloud.PolicyError, 'Upload exactly one HTML file'):
                        cloud.input_blob()

    def test_changed_or_removed_signal_is_rejected(self):
        graph = self.graph()
        source = SIGNAL_SOURCE.read_bytes()
        changed = bytes([source[0] ^ 1]) + source[1:]
        cases = [
            ({'filename': SIGNAL_PATH, 'status': 'modified', 'sha': git_blob(changed)}, 'differs from'),
            ({'filename': SIGNAL_PATH, 'status': 'modified'}, 'differs from'),
            ({'filename': SIGNAL_PATH, 'status': 'removed', 'sha': git_blob(source)}, 'was removed'),
            ({'filename': 'README.md', 'status': 'renamed', 'previous_filename': SIGNAL_PATH,
              'sha': git_blob(source)}, 'was removed'),
        ]
        with mock_api(graph):
            for file, reason in cases:
                with self.subTest(file=file), self.assertRaisesRegex(cloud.PolicyError, reason):
                    graph[COMMIT_PATH]['files'] = [file]
                    cloud.input_blob()

    def test_infra_only_commits_are_idle_and_upload_acceptance_is_unchanged(self):
        other_paths = {'inbox/a.html', 'inbox/b.HTML', '.github/workflows/x.yml',
                       'inbox/sub/a.html', 'other.txt'}
        paths = sorted(other_paths | {'README.md', 'inbox/README.md', SIGNAL_PATH})
        statuses = ('added', 'modified', 'removed')
        blob = git_blob(self.raw)
        signal_blob = git_blob(SIGNAL_SOURCE.read_bytes())
        graph = self.graph()
        commit = graph[COMMIT_PATH]
        tree = graph['/git/trees/' + INBOX_TREE]['tree']
        entry = tree[0]
        cases = 0
        with mock_api(graph):
            for size in range(6):
                for names in combinations(paths, size):
                    for file_statuses, parents in product(product(statuses, repeat=size), range(3)):
                        files = tuple(zip(names, file_statuses))
                        before = classify_before_signal(files, parents)
                        expected = before
                        if (before == 'reject' and files and not other_paths.intersection(names)
                                and (SIGNAL_PATH, 'removed') not in files):
                            expected = 'idle'
                        commit['parents'] = [{'sha': BASE}, {'sha': TREE}][:parents]
                        commit['files'] = [{'filename': name, 'status': status,
                                            'sha': signal_blob if name == SIGNAL_PATH else blob}
                                           for name, status in files]
                        if len(files) == 1 and names[0].startswith('inbox/'):
                            entry['path'] = names[0].removeprefix('inbox/')
                        with self.subTest(files=files, parents=parents):
                            try:
                                result = cloud.input_blob()
                            except cloud.PolicyError:
                                actual = 'reject'
                            else:
                                actual = 'idle' if result is None else 'upload'
                                if result is not None:
                                    self.assertEqual(result[0]['path'], names[0])
                                    self.assertEqual(result[1], self.raw)
                            self.assertEqual(actual, expected)
                            self.assertEqual(actual == 'upload', before == 'upload')
                        cases += 1
        self.assertEqual(cases, 63_201)

    def test_signal_and_upload_in_one_commit_are_rejected(self):
        graph = self.graph()
        graph[COMMIT_PATH]['files'] = [
            {'filename': SIGNAL_PATH, 'status': 'modified'},
            {'filename': 'inbox/x.html', 'status': 'added', 'sha': git_blob(self.raw)},
        ]
        with mock_api(graph), self.assertRaisesRegex(cloud.PolicyError, 'Upload exactly one HTML file'):
            cloud.input_blob()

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


class WorkflowTests(unittest.TestCase):
    def test_artifact_import_wakes_only_from_inbox_signal_on_main(self):
        workflow = IMPORT_WORKFLOW.read_text()
        self.assertIn('  workflow_dispatch:\n', workflow)
        self.assertIn('  workflow_run:\n'
                      '    workflows: [Artifact inbox upload signal]\n'
                      '    types: [completed]\n'
                      '    branches: [artifact-inbox]\n', workflow)
        self.assertIn("cron: '22 4 * * *'", workflow)
        self.assertNotIn("cron: '22 * * * *'", workflow)
        self.assertNotIn('pull_request_target', workflow)

        before_gate, marker, tail = workflow.partition('  stage:\n    if: >-\n')
        self.assertTrue(marker)
        gate, marker, after_gate = tail.partition('    runs-on:')
        self.assertTrue(marker)
        # Check the whole expression so each guard and its AND/OR scope are fixed.
        self.assertEqual(' '.join(gate.split()), ' '.join(f"""
            github.ref == 'refs/heads/main' && github.repository == 'Maokami/vliw-compiler-book' &&
            (github.event_name == 'workflow_dispatch' ||
             (vars.CLOUD_ARTIFACT_IMPORT == 'true' &&
              (github.event_name == 'schedule' ||
               (github.event_name == 'workflow_run' &&
                github.event.workflow_run.head_branch == 'artifact-inbox' &&
                github.event.workflow_run.event == 'push' &&
                github.event.workflow_run.head_repository.full_name == github.repository &&
                github.event.workflow_run.path == '{SIGNAL_PATH}'))))
        """.split()))
        self.assertNotRegex(before_gate + after_gate, r'github\.event\b')
        self.assertEqual(workflow.count('ref: ${{ github.sha }}\n          persist-credentials: false'), 3)
        self.assertNotIn('ref: artifact-inbox', workflow)

    def test_inbox_signal_has_no_permissions_checkout_secrets_or_expressions(self):
        source = TOOLS / 'artifact-inbox-signal.yml'
        lines = [line for line in source.read_text().splitlines()
                 if line.strip() and not line.lstrip().startswith('#')]
        name = lines[0].removeprefix('name: ')
        self.assertEqual(lines, [
            f'name: {name}',
            'on:',
            '  push:',
            '    branches: [artifact-inbox]',
            'permissions: {}',
            'jobs:',
            '  signal:',
            '    runs-on: ubuntu-latest',
            '    timeout-minutes: 1',
            '    steps:',
            '      - run: echo "Upload signal only"',
        ])
        workflow = IMPORT_WORKFLOW.read_text()
        self.assertIn(f'    workflows: [{name}]\n', workflow)
        self.assertEqual(f'.github/workflows/{source.name}', SIGNAL_PATH)
        self.assertEqual(cloud.SIGNAL, SIGNAL_PATH)
        self.assertIn(f"github.event.workflow_run.path == '{SIGNAL_PATH}'", workflow)
        self.assertFalse((TOOLS.parent / SIGNAL_PATH).exists())

    def test_importer_never_reads_event_payload(self):
        self.assertNotIn('GITHUB_EVENT', (TOOLS / 'cloud_artifact.py').read_text())


if __name__ == '__main__':
    unittest.main()
