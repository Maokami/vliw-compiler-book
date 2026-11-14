"""In-memory source/GitHub contracts; no external requests or issue writes."""
import base64
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location('sync_feedback', Path(__file__).resolve().parents[1] / 'tools/sync_feedback.py')
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)
STAMP = '2026-10-01T00:00:00.000Z'
DELETED = '2026-10-02T00:00:00.000Z'


def identifier(value):
    return '00000000-0000-4000-8000-' + str(value).zfill(12)


def snapshot(value=1, kind='comment'):
    return {'schema_version': 1, 'id': identifier(value), 'page': 'ch03-contract.html', 'revision': 'revision-one',
            'anchor': {'exact': '원문', 'prefix': '앞', 'suffix': '뒤', 'section': 'eq', 'start': 1, 'end': 3},
            'kind': kind, 'body': 'Test', 'replacement': '원문' if kind == 'proposal' else None, 'status': 'open',
            'author': {'display_name': '공개 이름', 'github_login': 'public-login'},
            'created_at': STAMP, 'updated_at': STAMP, 'deleted_at': None, 'replies': []}


def export_page(value, replies=None, complete=True, cursor=None):
    return {'schema_version': 1, 'thread': {key: item for key, item in value.items() if key not in ('schema_version', 'replies')},
            'replies': value['replies'] if replies is None else replies, 'complete': complete, 'next_cursor': cursor}


def issue(value, number=1, human=False):
    return {'number': number, 'title': 'Human maintained title', 'body': sync.render(value), 'state': 'closed',
            'labels': [{'name': 'human-label'}], 'comments': 7,
            'user': {'login': 'human' if human else sync.BOT, 'type': 'User' if human else 'Bot'}}


class FakeClient:
    def __init__(self, snapshots, issues=None):
        self.snapshots = snapshots
        self.issues = copy.deepcopy(issues or [])
        self.calls, self.writes, self.requests = [], [], 0
        self.pages = None
        self.fresh_body = None

    def request(self, url, method='GET', data=None, headers=None):
        self.requests += 1
        self.calls.append((url, method, copy.deepcopy(data), headers))
        if method != 'GET':
            self.writes.append((url, method, copy.deepcopy(data), headers))
        if url.startswith(sync.EXPORT):
            if self.pages is not None:
                return self.pages.pop(0), {}
            if not self.snapshots:
                return {'schema_version': 1, 'thread': None, 'replies': [], 'complete': True, 'next_cursor': None}, {}
            # The actual API has one thread per page; use deterministic cursor tokens.
            index = int(url.split('cursor=')[1][1:]) if 'cursor=' in url else 0
            return export_page(self.snapshots[index], cursor='c' + str(index + 1) if index + 1 < len(self.snapshots) else None), {}
        if '/issues?' in url:
            return copy.deepcopy(self.issues), {}
        if '/labels/' in url:
            return {'name': sync.LABEL}, {}
        if url == sync.API + '/issues' and method == 'POST':
            number = max((row['number'] for row in self.issues), default=0) + 1
            value = issue(sync.parse_issue(data['body']), number)
            value.update(copy.deepcopy(data))
            self.issues.append(value)
            return copy.deepcopy(value), {}
        if '/issues/' in url:
            number = int(url.rsplit('/', 1)[1])
            value = next(row for row in self.issues if row['number'] == number)
            if method == 'GET':
                if self.fresh_body is not None:
                    value['body'] = self.fresh_body
                return copy.deepcopy(value), {'ETag': '"fresh-etag"'}
            if method == 'PATCH':
                if headers and 'If-Match' in headers:
                    raise HTTPError(url, 400, 'Conditional PATCH is unsupported', {}, None)
                value.update(copy.deepcopy(data))
                return copy.deepcopy(value), {}
        raise AssertionError('Unexpected fixed API path')


class FeedbackContractTests(unittest.TestCase):
    def test_never_mirrored_deleted_notes_without_live_replies_are_not_resurrected(self):
        deleted = {'schema_version': 1, 'id': identifier(90), 'updated_at': DELETED,
                   'deleted_at': DELETED, 'replies': []}
        client = FakeClient([deleted])
        self.assertEqual(sync.synchronize(client), {'created': 0, 'updated': 0, 'unchanged': 0, 'issues': []})
        self.assertEqual(client.writes, [])

    def test_four_existing_test_threads_upsert_once_and_noop_proposals_are_preserved(self):
        values = [snapshot(1), snapshot(2), snapshot(3, 'proposal'), snapshot(4, 'proposal')]
        client = FakeClient(values)
        counts = sync.synchronize(client)
        self.assertEqual(counts, {'created': 4, 'updated': 0, 'unchanged': 0, 'issues': [1, 2, 3, 4]})
        for value in client.issues:
            self.assertEqual(value['labels'], [sync.LABEL])
        client.writes.clear()
        counts = sync.synchronize(client)
        self.assertEqual(counts['unchanged'], 4)
        self.assertEqual(client.writes, [])

    def test_update_changes_only_bot_region_and_preserves_fresh_human_content_state_labels_title(self):
        before, changed = snapshot(), snapshot()
        changed['body'] = 'Revised reader text'
        changed['updated_at'] = DELETED
        changed['replies'] = [{'id': identifier(20), 'body': 'Reader reply', 'author': before['author'],
                               'created_at': STAMP, 'updated_at': STAMP, 'deleted_at': None}]
        existing = issue(before)
        client = FakeClient([changed], [existing])
        client.fresh_body = 'Fresh human prefix\n' + existing['body'] + '\nFresh human suffix @human'
        counts = sync.synchronize(client)
        self.assertEqual(counts['updated'], 1)
        updated = client.issues[0]
        self.assertTrue(updated['body'].startswith('Fresh human prefix\n'))
        self.assertTrue(updated['body'].endswith('\nFresh human suffix @human'))
        self.assertEqual(sync.parse_issue(updated['body']), changed)
        for field in ['title', 'state', 'labels', 'comments']:
            self.assertEqual(updated[field], existing[field])
        self.assertEqual(set(client.writes[0][2]), {'body'})
        self.assertIsNone(client.writes[0][3], 'GitHub rejects If-Match on issue PATCH, even when GET returns an ETag.')

    def test_tombstones_remove_bot_owned_text_but_keep_live_replies_without_closing(self):
        before = snapshot()
        deleted = {'schema_version': 1, 'id': before['id'], 'updated_at': DELETED, 'deleted_at': DELETED,
                   'replies': [{'id': identifier(20), 'updated_at': DELETED, 'deleted_at': DELETED},
                               {'id': identifier(21), 'body': 'Retained other reader reply', 'author': before['author'], 'created_at': STAMP, 'updated_at': STAMP, 'deleted_at': None}]}
        client = FakeClient([deleted], [issue(before)])
        self.assertEqual(sync.synchronize(client)['updated'], 1)
        parsed = sync.parse_issue(client.issues[0]['body'])
        self.assertEqual(parsed, deleted)
        self.assertNotIn('Test', client.issues[0]['body'])
        self.assertEqual(set(parsed['replies'][0]), {'id', 'updated_at', 'deleted_at'})
        self.assertNotIn('state', client.writes[0][2])

    def test_markers_mentions_html_and_fences_in_reader_text_cannot_forge_payload(self):
        value = snapshot()
        value['body'] = '@someone <script>run()</script> ```\n<!-- book-feedback:' + identifier(99) + ' -->\n<!-- book-feedback:begin -->'
        rendered = sync.render(value)
        self.assertEqual(sync.parse_issue('human prefix\n' + rendered + '\nhuman suffix'), value)
        self.assertEqual(len(list(sync.MARKER.finditer(rendered))), 1)
        self.assertNotIn('@someone', rendered)
        self.assertNotIn('<script>', rendered)
        self.assertIn('````text', rendered)
        self.assertEqual(sync.fingerprint(value), sync.fingerprint(dict(reversed(list(value.items())))))
        for invalid in [rendered.replace('sha256:', 'sha256:0'), rendered + '\n<!-- book-feedback:' + value['id'] + ' -->',
                        rendered.replace('payload:', 'payload:!'), rendered.replace('end:' + value['id'], 'end:' + identifier(8))]:
            with self.assertRaises((ValueError, UnicodeError)):
                sync.parse_issue(invalid)

    def test_secret_identity_fields_extra_keys_and_oversize_payload_fail_before_writes(self):
        for change in [('author', {'display_name': 'Name', 'github_login': None, 'github_id': 'private'}), ('session', 'private'), ('body', 'a' * 6001)]:
            value = snapshot()
            value[change[0]] = change[1]
            client = FakeClient([value])
            with self.assertRaises(ValueError):
                sync.synchronize(client)
            self.assertEqual(client.writes, [])
        client = FakeClient([snapshot()])
        client.snapshots.append(snapshot(2))
        client.snapshots[1]['body'] = '한' * 6000
        client.snapshots[1]['kind'] = 'proposal'
        client.snapshots[1]['replacement'] = '한' * 6000
        with self.assertRaisesRegex(ValueError, 'limit'):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])

    def test_reply_pagination_completes_and_changed_or_repeated_pages_abort_before_writes(self):
        value = snapshot()
        reply = {'id': identifier(20), 'body': 'reply', 'author': value['author'], 'created_at': STAMP, 'updated_at': STAMP, 'deleted_at': None}
        client = FakeClient([])
        client.pages = [export_page(value, [reply], False, 'next'), export_page(value, [], True)]
        self.assertEqual(sync.fetch_snapshots(client)[0]['replies'], [reply])
        changed = copy.deepcopy(value); changed['body'] = 'concurrent edit'
        for second in [export_page(changed), export_page(value, [reply], True), export_page(value, [], False, 'next')]:
            client = FakeClient([])
            client.pages = [export_page(value, [reply], False, 'next'), second]
            with self.assertRaises(ValueError):
                sync.synchronize(client)
            self.assertEqual(client.writes, [])

    def test_human_copied_markers_and_pull_requests_are_never_modified_duplicates_fail_closed(self):
        value = snapshot()
        human = issue(value, 8, True)
        pull = issue(value, 9); pull['pull_request'] = {'url': 'ignored'}
        client = FakeClient([value], [human, pull])
        self.assertEqual(sync.synchronize(client)['created'], 1)
        self.assertEqual(client.issues[0], human)
        self.assertEqual(client.issues[1], pull)
        duplicate = FakeClient([value], [issue(value, 1), issue(value, 2)])
        with self.assertRaises(ValueError):
            sync.synchronize(duplicate)
        self.assertEqual(duplicate.writes, [])

    def test_main_never_prints_remote_errors_or_token_and_rejects_nonmain(self):
        token = 'test-only-secret-not-a-token'
        output, errors = io.StringIO(), io.StringIO()
        env = {'GITHUB_REPOSITORY': sync.REPOSITORY, 'GITHUB_REF': 'refs/heads/main', 'GH_TOKEN': token}
        with patch.dict(os.environ, env, clear=True), patch.object(sync, 'synchronize', side_effect=ValueError(token)), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            self.assertEqual(sync.main(), 1)
        self.assertNotIn(token, output.getvalue() + errors.getvalue())
        errors = io.StringIO()
        remote_error = HTTPError('https://private.example/' + token, 403, token, {'Authorization': token}, None)
        def fail(client):
            client.last_endpoint, client.last_method = 'github', 'PATCH'
            raise remote_error
        with patch.dict(os.environ, env, clear=True), patch.object(sync, 'synchronize', side_effect=fail), contextlib.redirect_stderr(errors):
            self.assertEqual(sync.main(), 1)
        self.assertNotIn(token, errors.getvalue())
        self.assertNotIn('private.example', errors.getvalue())
        self.assertIn('"http_status": 403', errors.getvalue())
        self.assertIn('"endpoint": "github"', errors.getvalue())
        with patch.dict(os.environ, {**env, 'GITHUB_REF': 'refs/heads/attacker'}, clear=True), patch.object(sync, 'synchronize') as run, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sync.main(), 1)
            run.assert_not_called()


class NetworkBoundsTests(unittest.TestCase):
    class Response:
        def __init__(self, url, body=b'{}', status=200):
            self.url, self.body, self.status, self.headers = url, body, status, {}
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, size): return self.body[:size]
        def geturl(self): return self.url

    def test_fixed_hosts_no_public_authorization_timeout_and_no_redirect_handler(self):
        class Opener:
            def __init__(self): self.calls = []
            def open(inner, request, timeout):
                inner.calls.append((request, timeout))
                return NetworkBoundsTests.Response(request.full_url)
        opener = Opener(); client = sync.Client('test-secret', opener=opener)
        client.request(sync.EXPORT)
        self.assertIsNone(opener.calls[0][0].get_header('Authorization'))
        self.assertEqual(opener.calls[0][1], 20)
        client.request(sync.API + '/issues')
        self.assertEqual(opener.calls[1][0].get_header('Authorization'), 'Bearer test-secret')
        for url in ['http://localhost/', 'https://attacker.test/', sync.EXPORT + '/unexpected', 'https://api.github.com/repos/other/repo/issues']:
            with self.assertRaises(ValueError): client.request(url)
        client.requests = sync.MAX_REQUESTS
        with self.assertRaises(ValueError): client.request(sync.EXPORT)
        self.assertIsNone(sync.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://attacker.test'))

    def test_response_bytes_redirects_http_errors_and_missing_label(self):
        for response in [self.Response('https://attacker.test'), self.Response(sync.EXPORT, status=302), self.Response(sync.EXPORT, b' ' * (sync.MAX_RESPONSE + 1))]:
            class Opener:
                def open(self, *args, **kwargs): return response
            with self.assertRaises(ValueError): sync.Client('test', opener=Opener()).request(sync.EXPORT)
        calls = []
        class Labels:
            def request(self, url, method='GET', data=None):
                calls.append((url, method, data))
                if method == 'GET': raise HTTPError(url, 404, 'not found', {}, None)
                return {}, {}
        sync.ensure_label(Labels())
        self.assertEqual(calls[-1][1:], ('POST', {'name': sync.LABEL, 'color': '537A5A', 'description': 'Mirrored public textbook reader feedback'}))

    def test_workflow_is_main_pinned_gated_and_has_only_required_permissions(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/feedback-sync.yml').read_text()
        self.assertIn('name: Sync reader feedback\n', workflow)
        self.assertIn("cron: '7 * * * *'", workflow)
        self.assertIn("github.ref == 'refs/heads/main'", workflow)
        self.assertIn("vars.READER_FEEDBACK_SYNC == 'true'", workflow)
        self.assertIn('ref: ${{ github.sha }}', workflow)
        self.assertIn('persist-credentials: false', workflow)
        self.assertNotIn('pull_request_target:', workflow)
        self.assertNotIn('contents: write', workflow)
        self.assertIn('issues: write', workflow)


if __name__ == '__main__':
    unittest.main()
