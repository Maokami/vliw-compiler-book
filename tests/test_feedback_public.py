import contextlib
import io
import itertools
import hashlib
import re
from unittest.mock import patch
import copy
import os
import sys
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import unittest
from urllib.error import HTTPError
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from test_feedback_sync import FakeClient, sync, issue, snapshot


def record(name='issue-12'):
    return json.loads((Path(__file__).parent / f'fixtures/public-feedback/{name}.json').read_text())


def connection(nodes):
    return {'nodes': nodes, 'pageInfo': {'hasNextPage': False, 'endCursor': None}}


def commented_row(number):
    comment = dict(record('closed-12')['comments']['nodes'][0], id=f'c{number}')
    return dict(record(), number=number, comments=connection([comment]))


class PublicClient(FakeClient):
    def __init__(self):
        super().__init__([])
        self.rows = {'issues': [record()], 'discussions': []}
        self.lookups = []

    def request(self, url, method='GET', data=None, headers=None):
        if url == 'https://api.github.com/graphql':
            self.requests += 1
            variables = data['variables']
            if data['query'] == sync.COMMENT_QUERY:
                rows = {}
                for group in self.rows.values():
                    for row in group:
                        for root in row['comments']['nodes']:
                            for c in [root, *root.get('replies', {}).get('nodes', [])]:
                                rows[c['id']] = {
                                    **c,
                                    'parent': {
                                        'number': row['number'],
                                        'repository': {'nameWithOwner': sync.REPOSITORY},
                                    },
                                }
                return {'data': {'nodes': [rows[i] for i in variables['ids']]}}, {}
            if data['query'] == sync.CATEGORY_QUERY:
                repo = {'discussionCategory': {'id': 'qa'}}
            elif data['query'] in sync.LIST_QUERIES.values():
                kind = next(k for k, q in sync.LIST_QUERIES.items() if q == data['query'])
                start = int(variables['cursor'] or 0)
                rows = self.rows[kind]
                page = connection([{'number': r['number']} for r in rows[start : start + 100]])
                if start + 100 < len(rows):
                    page['pageInfo'].update(hasNextPage=True, endCursor=str(start + 100))
                repo = {kind: page}
            else:
                queries = (
                    sync.LOOKUP_IDS_QUERIES
                    if data['query'] in sync.LOOKUP_IDS_QUERIES.values()
                    else sync.LOOKUP_QUERIES
                )
                kind = next(k for k, q in queries.items() if q == data['query'])
                self.lookups.append((kind, variables['n']))
                node = next((r for r in self.rows[kind + 's'] if r['number'] == variables['n']), None)
                repo = {kind: copy.deepcopy(node)}
                if node is not None and queries is sync.LOOKUP_IDS_QUERIES:
                    for root in repo[kind]['comments']['nodes']:
                        replies = root.get('replies')
                        if replies is not None:
                            replies['nodes'] = [{'id': c['id']} for c in replies['nodes']]
                        for key in set(root) - {'id', 'replies'}:
                            del root[key]
                if node is None:
                    return {
                        'data': {'repository': repo},
                        'errors': [{'type': 'NOT_FOUND', 'path': ['repository', kind]}],
                    }, {}
            return {'data': {'repository': repo}}, {}
        if '/pulls?' in url:
            self.requests += 1
            return [], {}
        if '/issues?' in url:
            self.requests += 1
            query = parse_qs(urlsplit(url).query)
            size = int(query['per_page'][0])
            start = (int(query['page'][0]) - 1) * size
            page = copy.deepcopy(self.issues[start : start + size])
            for row in page:
                row['labels'] = [{'name': l} if isinstance(l, str) else l for l in row['labels']]
            return page, {}
        if url == sync.API + '/issues' and method == 'POST' and data['title'] == sync.SCAN_TITLE:
            self.requests += 1
            number = max((row['number'] for row in self.issues), default=0) + 1
            row = {'number': number, **data, 'state': 'open', 'user': {'login': sync.BOT, 'type': 'Bot'}}
            self.issues.append(row)
            self.writes.append((url, method, copy.deepcopy(data), headers))
            return copy.deepcopy(row), {}
        value, meta = super().request(url, method, data, headers)
        if method == 'POST' and url == sync.API + '/issues':
            self.issues[-1].update(state='open', labels=[{'name': n} for n in data['labels']])
        return value, meta


class PublicFeedback(unittest.TestCase):
    def test_empty_checkpoint_listing_exits_zero_and_allows_lifecycle(self):
        import feedback_lifecycle as life

        client = self.empty_checkpoint_client()
        original = copy.deepcopy(client.issues)
        for _ in range(2):
            client.requests = 0
            status, output, errors = self.run_sync_main(client)
            self.assertEqual(status, 0, errors)
            self.assertEqual(errors, '')
            self.assertEqual(client.requests, 4)
            result = json.loads(output)
            self.assertEqual((result['created'], result['updated'], result['checkpoint_writes']), (0, 0, 0))
            self.assertEqual(result['unchanged'], 1)

            # A successful sync exit allows the workflow to run this next step.
            client.requests = 0
            lifecycle = life.reconcile(client)
            self.assertEqual((lifecycle['planned'], lifecycle['updated'], lifecycle['checkpoint_writes']), (0, 0, 0))
            self.assertEqual(client.requests, 2)
            self.assertEqual(client.lookups, [])
            self.assertEqual(client.writes, [])
            self.assertEqual(client.issues, original)

    def test_empty_checkpoint_listing_does_not_hide_lookup_failures(self):
        for failure in ('http', 'graphql', 'read-budget'):
            with self.subTest(failure=failure):
                client = self.empty_checkpoint_client()
                request = client.request

                def fail_listing(url, method='GET', data=None, headers=None):
                    if data and data.get('query') == sync.LIST_QUERIES['discussions']:
                        if failure == 'http':
                            raise HTTPError(url, 503, 'Fixture outage', {}, None)
                        if failure == 'graphql':
                            response, meta = request(url, method, data, headers)
                            response['errors'] = [{'type': 'FORBIDDEN', 'path': ['repository', 'discussions']}]
                            return response, meta
                    return request(url, method, data, headers)

                limit = sync.MAX_REQUESTS
                if failure == 'read-budget':
                    client.rows['issues'].append(record())
                    limit = sync.MAX_NEW_MIRRORS + 3 + 4
                with patch.object(client, 'request', side_effect=fail_listing), patch.object(sync, 'MAX_REQUESTS', limit):
                    status, output, errors = self.run_sync_main(client)
                self.assertEqual((status, output), (1, ''))
                diagnostic = json.loads(errors.split(': ', 1)[1])
                self.assertEqual(diagnostic['error_type'], 'HTTPError' if failure == 'http' else 'ValueError')
                if failure == 'http':
                    self.assertEqual(diagnostic['http_status'], 503)
                self.assertEqual(client.writes, [])

    @staticmethod
    def empty_checkpoint_client():
        client = PublicClient()
        client.rows['issues'] = []
        client.last_endpoint, client.last_method = 'public-graphql', 'POST'
        deleted = dict(sync.identity('issue', 12), status='missing', deleted_at='source-missing', replies=[])
        client.issues = [
            dict(issue(deleted, 1), labels=[{'name': sync.LABEL}, {'name': 'feedback:source-deleted'}]),
            dict(issue(deleted, 2), title=sync.SCAN_TITLE, body=sync.SCAN_MARKER + '{"mirror":12,"lifecycle":12}', labels=[]),
        ]
        return client

    @staticmethod
    def run_sync_main(client):
        output, errors = io.StringIO(), io.StringIO()
        env = {'GITHUB_REPOSITORY': sync.REPOSITORY, 'GITHUB_REF': 'refs/heads/main', 'GH_TOKEN': 'fixture'}
        with patch.dict(os.environ, env, clear=True), patch.object(sync, 'Client', return_value=client), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = sync.main()
        return status, output.getvalue(), errors.getvalue()

    def test_intake_bot_issue_enters_existing_mirror_with_cited_page(self):
        source = record()
        source['author'] = {'__typename': 'Bot', 'login': 'vliw-reader-intake[bot]'}
        source['title'] = '[ch02-machine] Scheduling question'
        source['body'] = (
            sync.PAGES + '/course/ch02-machine.html#overlap-reservations\n\n'
            'Revision: ' + 'a' * 40 + '\n\nKind: question\n\nLanguage: en\n\n'
            'How does this differ from ' + sync.PAGES + '/course/ch01-ilp.html?\n\n'
            '<!-- reader-intake: synthetic-receipt -->'
        )
        client = PublicClient()
        client.rows['issues'] = [source]
        self.assertEqual(sync.synchronize(client)['created'], 1)
        mirror = sync.parse_issue(client.issues[0]['body'])
        self.assertEqual(mirror['page'], 'ch02-machine.html')
        self.assertEqual(mirror['author']['github_login'], 'vliw-reader-intake[bot]')
        self.assertEqual(mirror['status'], 'open')

    def test_public_issue_creates_one_mirror_and_rerun_writes_nothing(self):
        client = PublicClient()
        self.assertEqual(sync.synchronize(client)['created'], 1)
        mirror = client.issues[0]
        self.assertEqual(mirror['title'], '[Reader issue] public #12')
        self.assertEqual(mirror['labels'], [{'name': 'book-feedback'}])
        snap = sync.parse_issue(mirror['body'])
        self.assertEqual(snap['page'], 'ch03-contract.html')
        self.assertEqual(
            snap['id'],
            str(uuid.uuid5(uuid.NAMESPACE_URL, 'https://github.com/Maokami/vliw-compiler-book#12')),
        )
        client.writes.clear()
        self.assertEqual(sync.synchronize(client)['unchanged'], 1)
        self.assertEqual(client.writes, [])

    def test_issue_converted_to_discussion_keeps_mirror(self):
        client = PublicClient()
        sync.synchronize(client)
        client.rows = {'issues': [], 'discussions': [record('discussion-12')]}
        self.assertEqual(sync.synchronize(client)['updated'], 1)
        self.assertEqual(len(client.issues), 1)
        self.assertEqual(sync.parse_issue(client.issues[0]['body'])['kind'], 'question')

    def test_discussion_edit_updates_same_mirror_and_changes_fingerprint(self):
        client = PublicClient()
        row = record('discussion-12')
        client.rows = {'issues': [], 'discussions': [row]}
        sync.synchronize(client)
        before = sync.parse_issue(client.issues[0]['body'])
        row['body'] += ' edited'
        client.writes.clear()
        sync.synchronize(client)
        after = sync.parse_issue(client.issues[0]['body'])
        self.assertEqual(before['id'], after['id'])
        self.assertNotEqual(sync.fingerprint(before), sync.fingerprint(after))
        self.assertEqual([w[1] for w in client.writes], ['PATCH'])

    def test_fingerprint_ignores_status_labels_activity_and_maintainer_comments(self):
        digest = sync.fingerprint(sync.public_snapshot('issue', record()))
        for status, association, minimized, bot, label in itertools.product(
            ['open', 'closed', 'unlisted'],
            ['NONE', 'OWNER', 'MEMBER', 'COLLABORATOR'],
            [True, False],
            [True, False],
            ['test', 'priority'],
        ):
            row = record('closed-12')
            c = row['comments']['nodes'][0]
            c.update(authorAssociation=association, isMinimized=minimized)
            c['author']['__typename'] = 'Bot' if bot else 'User'
            row['closed'] = status == 'closed'
            row['labels']['nodes'] = [{'name': label}] + (
                [{'name': 'textbook feedback'}] if status != 'unlisted' else []
            )
            row['updatedAt'] = 'changed'
            value = sync.public_snapshot('issue', row)
            self.assertEqual(value['status'], status)
            self.assertEqual(sync.fingerprint(value) == digest, association != 'NONE' or minimized or bot)

    def test_truncated_body_edit_beyond_cap_changes_fingerprint(self):
        row = dict(record(), body='a' * 6500)
        before = sync.public_snapshot('issue', row)
        after = sync.public_snapshot('issue', dict(row, body=row['body'] + 'x'))
        self.assertTrue(after['truncated'])
        self.assertEqual(before['body'], after['body'])
        self.assertNotEqual(sync.fingerprint(before), sync.fingerprint(after))

    def test_reader_reply_changes_fingerprint(self):
        row = record('discussion-12')
        c = record('closed-12')['comments']['nodes'][0]
        c['replies'] = connection([{**c, 'id': 'reply', 'authorAssociation': 'NONE'}])
        row['comments'] = connection([c])
        value = sync.public_snapshot('discussion', row)
        self.assertEqual([r['id'] for r in value['replies']], ['reply'])
        self.assertNotEqual(
            sync.fingerprint(value),
            sync.fingerprint(sync.public_snapshot('discussion', record('discussion-12'))),
        )

    def test_full_hash_survives_byte_budget_and_includes_undisplayed_logins(self):
        row = record('closed-12')
        c = row['comments']['nodes'][0]
        row['comments'] = connection(
            [
                {**copy.deepcopy(c), 'id': str(i), 'body': '한' * 2000, 'authorAssociation': 'NONE'}
                for i in range(51)
            ]
        )
        before = sync.public_snapshot('issue', row)
        row['comments']['nodes'][-1]['author']['login'] = 'changed'
        after = sync.public_snapshot('issue', row)
        self.assertTrue(before['truncated'])
        self.assertEqual(before['replies'], after['replies'])
        self.assertLess(len(before['replies']), 50)
        self.assertLessEqual(len(sync.render(after).encode()), 50000)
        self.assertNotEqual(sync.fingerprint(before), sync.fingerprint(after))

    def test_public_close_and_maintainer_comment_after_applied_do_not_reopen(self):
        client = PublicClient()
        sync.synchronize(client)
        mirror = client.issues[0]
        previous = sync.parse_issue(mirror['body'])
        mirror.update(state='closed', labels=[{'name': 'feedback:applied'}])
        client.rows['issues'] = [record('closed-12')]
        sync.synchronize(client)
        self.assertEqual(set(client.writes[-1][2]), {'body'})
        self.assertEqual(sync.parse_issue(mirror['body']), {**previous, 'status': 'closed'})

    def test_closed_source_edit_is_reviewed_when_the_source_reopens(self):
        client = PublicClient()
        sync.synchronize(client)
        mirror = client.issues[0]
        mirror.update(state='closed', labels=[{'name': sync.LABEL}, {'name': 'feedback:applied'}, {'name': 'editor'}])
        source = client.rows['issues'][0]
        source['closed'] = True
        sync.synchronize(client)
        for text in ('First revision', 'Second revision'):
            source['body'] = text
            sync.synchronize(client)
            self.assertEqual(sync.parse_issue(mirror['body'])['body'], text)
            self.assertEqual(mirror['state'], 'closed')
            self.assertEqual(sync.synchronize(client)['updated'], 0)

        source['closed'] = False
        sync.synchronize(client)
        self.assertEqual(mirror['state'], 'open')
        self.assertCountEqual(mirror['labels'], [sync.LABEL, 'feedback:needs-review', 'editor'])
        self.assertEqual(sync.synchronize(client)['updated'], 0)

    def test_status_only_reopen_ignores_marker_in_quoted_or_human_text(self):
        client = PublicClient()
        source = client.rows['issues'][0]
        source.update(closed=True, body='Example: <!-- review-pending -->')
        sync.synchronize(client)
        mirror = client.issues[0]
        mirror.update(state='closed', labels=[{'name': 'feedback:applied'}])
        mirror['body'] += '\nHuman note: <!-- review-pending -->'

        source['closed'] = False
        sync.synchronize(client)
        self.assertEqual(mirror['state'], 'closed')
        self.assertEqual(set(client.writes[-1][2]), {'body'})
        self.assertTrue(mirror['body'].endswith('Human note: <!-- review-pending -->'))

    def test_public_instructions_and_markers_are_data_only(self):
        client = PublicClient()
        client.rows['issues'] = [record('inert-12')]
        sync.synchronize(client)
        payload = client.writes[0][2]
        self.assertEqual(set(payload), {'title', 'labels', 'body'})
        self.assertEqual(payload['title'], '[Reader issue] public #12')
        self.assertEqual(payload['labels'], ['book-feedback'])
        self.assertEqual(len(sync.MARKER.findall(payload['body'])), 1)
        self.assertIn('&lt;!--', payload['body'])
        self.assertIn('@\u200bMaokami', payload['body'])
        self.assertEqual(sync.parse_issue(payload['body'])['body'], client.rows['issues'][0]['body'])

    def test_rendered_mirror_has_no_public_reference_outside_fence(self):
        value = sync.public_snapshot('issue', record('inert-12'))
        rendered = sync.render(value)
        fence = re.search(r'^(`+)text$', rendered, re.M)[1]
        before, content = rendered.split(fence + 'text\n')
        inside, after = content.split('\n' + fence + '\n')
        self.assertIn(value['url'], inside)
        self.assertNotIn(value['url'], before + after)

    def test_sites_era_mirrors_are_not_duplicated_or_closed(self):
        import feedback_lifecycle as life

        client = PublicClient()
        client.rows['issues'] = []
        for state, numbers in record('sites-era').items():
            for n in numbers:
                client.issues.append(dict(issue(snapshot(n), n), state=state, labels=[{'name': sync.LABEL}]))
        sync.synchronize(client)
        life.reconcile(client)
        self.assertEqual(client.writes, [])
        client.rows['issues'].append(record())
        self.assertEqual(sync.synchronize(client)['created'], 1)
        self.assertEqual(len(client.writes), 1)

    def test_deleted_public_issue_becomes_tombstone_and_closes_source_deleted(self):
        import feedback_lifecycle as life

        client = PublicClient()
        sync.synchronize(client)
        client.rows['issues'] = []
        client.issues[0].update(state='open', labels=[{'name': sync.LABEL}])
        sync.synchronize(client)
        self.assertEqual(sync.parse_issue(client.issues[0]['body'])['status'], 'missing')
        life.reconcile(client)
        self.assertIn('feedback:source-deleted', client.issues[0]['labels'])
        self.assertEqual(client.issues[0]['state'], 'closed')

    def test_unconfirmed_missing_source_aborts_without_writes(self):
        client = PublicClient()
        sync.synchronize(client)
        client.rows['issues'] = []
        client.writes.clear()
        original = client.request
        for error in [
            [],
            [{'type': 'FORBIDDEN', 'path': ['repository', 'discussion']}],
            [{'type': 'NOT_FOUND', 'path': ['repository', 'issue']}],
        ]:

            def request(url, method='GET', data=None):
                if data and data.get('query') == sync.LOOKUP_QUERIES['discussion']:
                    return {'data': {'repository': {'discussion': None}}, 'errors': error}, {}
                return original(url, method, data)

            with patch.object(client, 'request', side_effect=request), self.assertRaises(ValueError):
                sync.synchronize(client)
            self.assertEqual(client.writes, [])

    def test_incomplete_listing_or_limits_fail_before_writes(self):
        client = PublicClient()
        row = dict(record(), number=13)
        row['comments']['pageInfo']['hasNextPage'] = True
        client.rows['issues'].append(row)
        with self.assertRaises(ValueError):
            sync.synchronize(client)
        client.rows['issues'].pop()
        client.requests = sync.MAX_REQUESTS - 2
        with self.assertRaises(ValueError):
            sync.synchronize(client)
        client.requests = 0
        original = client.request

        def broken(url, method='GET', data=None):
            if data and data.get('query') == sync.LIST_QUERIES['discussions']:
                return {
                    'data': {
                        'repository': {
                            'discussions': {'nodes': [], 'pageInfo': {'hasNextPage': True, 'endCursor': None}}
                        }
                    }
                }, {}
            return original(url, method, data)

        with patch.object(client, 'request', side_effect=broken), self.assertRaises(ValueError):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])

    def test_public_reads_are_fixed_graphql_queries_and_writes_only_private(self):
        client = sync.Client('test')
        for url, data in [
            (sync.GRAPHQL, {'query': 'mutation {x}', 'variables': {}}),
            (sync.GRAPHQL, {'query': sync.CATEGORY_QUERY, 'variables': {}, 'extensions': {}}),
            (sync.API + '-public/issues', {}),
            ('https://archive.example' + '/api/feedback/export', {}),
        ]:
            with self.assertRaises(ValueError):
                client.request(url, 'POST', data)
        self.assertTrue(all(q.startswith('query') and 'mutation' not in q for q in sync.READ_QUERIES))

    def test_dry_run_makes_no_writes(self):
        client = PublicClient()
        client.dry_run = True
        self.assertEqual(sync.synchronize(client)['planned'], 1)
        self.assertEqual(client.writes, [])
        with self.assertRaises(ValueError):
            sync.Client('test', dry_run=True).request(sync.API + '/issues', 'POST', {})

    def test_reopen_matches_reference_on_finite_domain(self):
        for state, managed, changed, status in itertools.product(
            ('open', 'closed'), (False, True), (False, True), ('open', 'unlisted', 'closed')
        ):
            old = sync.public_snapshot('issue', record())
            row = record()
            row['body'] += '!' if changed else ''
            row['closed'] = status == 'closed'
            if status == 'unlisted':
                row['labels'] = connection([])
            new = sync.public_snapshot('issue', row)
            mirror = dict(issue(old), state=state, labels=[{'name': 'feedback:applied'}] if managed else [])
            c = FakeClient([new], [mirror])
            sync.apply_snapshots(c, [new], {old['id']: mirror})
            self.assertEqual(bool(c.writes), changed or status != 'open')
            reopened = bool(c.writes and c.writes[0][2].get('state') == 'open')
            self.assertEqual(reopened, state == 'closed' and managed and changed and status == 'open')
            view = {k: v for k, v in new.items() if k != 'status'}
            expected = hashlib.sha256(
                json.dumps(view, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
            ).hexdigest()
            self.assertEqual(sync.fingerprint(new), expected)

    def test_dry_run_workflow_is_read_only_and_cannot_trigger_ai(self):
        root = Path(__file__).resolve().parents[1]
        preview = (root / '.github/workflows/feedback-sync-dry-run.yml').read_text()
        self.assertIn('on: workflow_dispatch\npermissions:\n  discussions: read\n  contents: read\n  issues: read\njobs:', preview)
        self.assertEqual(
            re.findall(r'(?m)^\s*- run: (.+)$', preview), ['python3 tools/sync_feedback.py --dry-run']
        )
        self.assertNotIn('write', preview)
        admission = (root / '.github/workflows/continuous-ai.yml').read_text()
        self.assertNotIn('Preview reader feedback sync', admission)
        self.assertIn('.github/workflows/feedback-sync.yml', admission)
    def test_retired_snapshots_do_not_bind_to_reused_numbers(self):
        row = issue(sync.public_snapshot('issue', record()))
        current = sync.mirror_index([row])
        self.assertEqual(len(current), 1)
        for identifier in sync.ARCHIVED_IDS:
            frozen = dict(row, body=f'<!-- book-feedback:{identifier} -->')
            self.assertEqual(sync.mirror_index([frozen, row]), current)

    def test_listing_paginates_and_preserves_unlisted_conversion(self):
        client = PublicClient()
        sync.synchronize(client)
        client.rows['issues'] = []
        client.rows['discussions'] = [dict(record('discussion-12'), category={'slug': 'general'})]
        original = client.request
        cursors = []

        def paginated(url, method='GET', data=None):
            if data and data.get('query') == sync.LIST_QUERIES['issues']:
                cursor = data['variables']['cursor']
                cursors.append(cursor)
                page = connection([{'number': 13}]) if cursor is None else connection([])
                if not cursor:
                    page['pageInfo'].update(hasNextPage=True, endCursor='next')
                return {'data': {'repository': {'issues': page}}}, {}
            if data and data.get('query') == sync.LIST_QUERIES['discussions']:
                return {'data': {'repository': {'discussions': connection([])}}}, {}
            return original(url, method, data)

        client.rows['issues'].append(dict(record(), number=13))
        with patch.object(client, 'request', side_effect=paginated):
            sync.synchronize(client)
        self.assertEqual(cursors, [None, 'next'])
        converted = sync.parse_issue(client.issues[0]['body'])
        self.assertEqual((converted['source'], converted['status']), ('public-discussion', 'unlisted'))

    def test_body_budget_without_replies_and_malformed_public_metadata(self):
        value = sync.public_snapshot('issue', dict(record(), body='\x00' * 6000))
        self.assertTrue(value['truncated'])
        self.assertLess(len(value['body']), 6000)
        for bad in [
            dict(value, url='https://other.invalid'),
            dict(value, status='resolved'),
            dict(value, author={'email': 'private'}),
            dict(value, unexpected=True),
        ]:
            with self.assertRaises(ValueError):
                sync.render(bad)

    def test_snapshot_matches_adjusted_reference_seed_62(self):
        import random

        rng = random.Random(62)
        # Independent normalized reference (C1). Hash all kept logins before clipping previews.
        for i in range(80):
            row = record('closed-12')
            sample = row['comments']['nodes'][0]
            row['comments']['nodes'] = [
                {
                    **sample,
                    'id': str(n),
                    'authorAssociation': rng.choice(['NONE', 'OWNER']),
                    'isMinimized': rng.choice([False, True]),
                    'body': '댓' * rng.randrange(2100),
                }
                for n in range(rng.randrange(5))
            ]
            row.update(
                number=i + 1, body='의' * rng.randrange(6400), title='[index] 의견', closed=bool(i % 2)
            )
            kept = [
                c
                for c in row['comments']['nodes']
                if c['authorAssociation'] == 'NONE' and not c['isMinimized']
            ]
            content = [row['title'], row['body'], 'reader1', [[c['id'], 'Maokami', c['body']] for c in kept]]
            raw = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
            expected = {
                'schema_version': 2,
                'source': 'public-issue',
                'kind': 'issue',
                'number': i + 1,
                'url': f'https://github.com/Maokami/vliw-compiler-book/issues/{i + 1}',
                'id': str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL, f'https://github.com/Maokami/vliw-compiler-book#{i + 1}'
                    )
                ),
                'title': row['title'],
                'body': row['body'][:6000],
                'status': 'closed' if row['closed'] else 'open',
                'source_sha256': hashlib.sha256(raw).hexdigest(),
                'created_at': row['createdAt'],
                'deleted_at': None,
                'author': {'github_login': 'reader1'},
                'page': 'index.html',
                'replies': [
                    {
                        'id': c['id'],
                        'author': {'github_login': 'Maokami'},
                        'created_at': c['createdAt'],
                        'body': c['body'][:2000],
                    }
                    for c in kept
                ],
                'truncated': len(row['body']) > 6000 or any(len(c['body']) > 2000 for c in kept),
            }
            actual = sync.public_snapshot('issue', row)
            if len(actual['replies']) < len(expected['replies']):
                # The standalone byte-budget case separately checks that the dropped tail still affects the hash.
                expected['replies'] = expected['replies'][: len(actual['replies'])]
                expected['truncated'] = True
            self.assertEqual(actual, expected)

    def test_budget_too_small_for_metadata_fails_before_write(self):
        client = PublicClient()
        with patch.object(sync, 'MAX_BODY', 60), self.assertRaisesRegex(ValueError, 'metadata exceeds'):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])

    def test_cli_rejects_unknown_flag(self):
        import runpy

        script = str(Path(__file__).resolve().parents[1] / 'tools/sync_feedback.py')
        with (
            patch.object(sys, 'argv', [script, '--dryrun']),
            self.assertRaisesRegex(SystemExit, 'Expected optional'),
        ):
            runpy.run_path(script, run_name='__main__')

    def test_issue_101_and_discussion_120_comments_do_not_block_other_sources(self):
        import contextlib
        import io

        reader = dict(record('closed-12')['comments']['nodes'][0], authorAssociation='NONE')
        comments = [dict(reader, id=f'c{i}', body=f'body-{i}') for i in range(120)]
        issue_row = dict(record(), number=31, comments=connection(comments[:100]))
        issue_row['comments']['pageInfo']['hasNextPage'] = True
        discussion = dict(
            record('discussion-12'),
            number=32,
            comments=connection(
                [
                    dict(
                        comments[i],
                        id='d' + comments[i]['id'],
                        replies=connection([dict(c, id='d' + c['id']) for c in comments[i + 1 : i + 3]]),
                    )
                    for i in range(0, 120, 3)
                ]
            ),
        )
        client = PublicClient()
        client.rows['issues'].append(issue_row)
        client.rows['discussions'].append(discussion)
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            self.assertEqual(sync.synchronize(client)['created'], 3)
        for row in client.issues[1:]:
            snap = sync.parse_issue(row['body'])
            self.assertTrue(snap['replies_truncated'])
            self.assertIn(str(snap['number']), output.getvalue())
            content = [
                snap['title'],
                snap['body'],
                'reader1',
                [
                    [('d' if snap['number'] == 32 else '') + c['id'], 'Maokami', c['body']]
                    for c in comments[:100]
                ],
            ]
            self.assertEqual(snap['source_sha256'], hashlib.sha256(sync.canonical(content)).hexdigest())

    def test_148_new_sources_resume_oldest_first(self):
        client = PublicClient()
        client.rows['issues'] = [commented_row(n) for n in range(148, 0, -1)]
        for created, deferred in [(50, 98), (50, 48), (48, 0)]:
            client.requests = 0
            before = len(client.issues)
            result = sync.synchronize(client)
            self.assertEqual(result['created'], created)
            self.assertEqual(result['deferred_creates'], deferred)
            self.assertEqual(
                [sync.parse_issue(i['body'])['number'] for i in client.issues[before:]],
                list(range(before + 1, before + created + 1)),
            )
            self.assertLessEqual(client.requests, 205)
        self.assertEqual(len(client.issues), 148)

    def test_74_deletions_resume_without_rechecking_confirmed_tombstones(self):
        import feedback_lifecycle as life

        client = PublicClient()
        client.rows['issues'] = [commented_row(n) for n in range(1, 75)]
        for row in client.rows['issues']:
            n = row['number']
            live = sync.public_snapshot('issue', row)
            client.issues.append(dict(issue(live, n), state='open', labels=[{'name': sync.LABEL}]))
        self.assertEqual(sync.synchronize(client)['unchanged'], 74)
        self.assertEqual(client.requests, 78)
        client.rows['issues'].clear()
        client.lookups.clear()
        client.requests = 0
        self.assertEqual(sync.synchronize(client)['updated'], 74)
        self.assertEqual(len(client.lookups), 148)
        client.lookups.clear()
        for planned, deferred in [(50, 24), (24, 0)]:
            client.requests = 0
            result = life.reconcile(client)
            self.assertEqual((result['planned'], result['deferred_deletions']), (planned, deferred))
            self.assertEqual(client.lookups, [])
            self.assertLessEqual(client.requests, 450)
        self.assertTrue(all(i['state'] == 'closed' for i in client.issues))

    def test_large_comment_read_splits_and_checks_the_parent_before_writes(self):
        client = PublicClient()
        reader = dict(record('closed-12')['comments']['nodes'][0], authorAssociation='NONE')
        client.rows['issues'][0]['comments'] = connection([dict(reader, id=str(i)) for i in range(3)])
        request = client.request
        groups = []

        def split(url, method='GET', data=None):
            if data and data.get('query') == sync.LOOKUP_QUERIES['issue']:
                raise sync.ResponseTooLarge('Response exceeds limit')
            if data and data.get('query') == sync.COMMENT_QUERY:
                groups.append(list(data['variables']['ids']))
                if len(groups[-1]) > 1:
                    raise sync.ResponseTooLarge('Response exceeds limit')
            return request(url, method, data)

        with patch.object(client, 'request', side_effect=split):
            sync.synchronize(client)
        self.assertEqual([g for g in groups if len(g) == 1], [['0'], ['1'], ['2']])
        client.writes.clear()

        def transferred(url, method='GET', data=None):
            if data and data.get('query') == sync.LOOKUP_QUERIES['issue']:
                raise sync.ResponseTooLarge('Response exceeds limit')
            value, headers = request(url, method, data)
            if data and data.get('query') == sync.COMMENT_QUERY:
                value['data']['nodes'][0]['parent']['repository']['nameWithOwner'] = 'other/repo'
            return value, headers

        with (
            patch.object(client, 'request', side_effect=transferred),
            self.assertRaisesRegex(ValueError, 'parent'),
        ):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])

    def test_indivisible_comment_response_still_enforces_network_limit(self):
        client = PublicClient()
        with patch.object(client, 'request', side_effect=sync.ResponseTooLarge('Response exceeds limit')):
            with self.assertRaises(sync.ResponseTooLarge):
                sync.read_comment_bodies(client, 12, ['one'])

    def test_sampling_metadata_alone_does_not_reopen_an_applied_mirror(self):
        row = record('closed-12')
        row['closed'] = False
        admin = row['comments']['nodes'][0]
        row['comments'] = connection([dict(admin, id=str(i)) for i in range(100)])
        client = PublicClient()
        client.rows['issues'] = [row]
        sync.synchronize(client)
        old = sync.parse_issue(client.issues[0]['body'])
        client.issues[0].update(state='closed', labels=[{'name': 'feedback:applied'}])
        row['comments']['pageInfo']['hasNextPage'] = True
        sync.synchronize(client)
        new = sync.parse_issue(client.issues[0]['body'])
        self.assertEqual(new, dict(old, replies_truncated=True))
        self.assertEqual(sync.fingerprint(old), sync.fingerprint(new))
        self.assertEqual(client.issues[0]['state'], 'closed')

    def test_all_sources_checked_even_when_last_create_is_deferred(self):
        for scenario in ('disappeared', 'ineligible', 'cursor'):
            client = PublicClient()
            client.rows['issues'] = [dict(record(), number=n) for n in range(1, 150)]
            request = client.request

            def unstable(url, method='GET', data=None):
                if (
                    data
                    and data.get('query') == sync.LOOKUP_QUERIES['issue']
                    and data['variables']['n'] == 149
                ):
                    if scenario == 'disappeared':
                        client.rows['issues'].pop()
                    if scenario == 'ineligible':
                        client.rows['issues'][-1]['labels'] = connection([])
                value, headers = request(url, method, data)
                if (
                    scenario == 'cursor'
                    and data
                    and data.get('query') == sync.LIST_QUERIES['issues']
                    and data['variables']['cursor']
                ):
                    page = value['data']['repository']['issues']
                    page['pageInfo'] = {'hasNextPage': True, 'endCursor': '100'}
                return value, headers

            message = {
                'cursor': 'Incomplete public listing',
                'disappeared': 'Listed source disappeared',
                'ineligible': 'Public listing changed',
            }[scenario]
            with (
                patch.object(client, 'request', side_effect=unstable),
                self.assertRaisesRegex(ValueError, message),
            ):
                sync.synchronize(client)
            self.assertEqual(client.writes, [])

    def test_json_encoded_issue_body_fits_the_transport_budget(self):
        value = sync.public_snapshot('issue', dict(record(), body='\x00' * 3700))
        self.assertTrue(value['truncated'])
        self.assertLessEqual(len(sync.canonical(sync.render(value))), sync.MAX_BODY)

    def test_200_commented_sources_apply_120_changes_within_budget(self):
        client = PublicClient()
        client.rows['issues'] = []
        for n in range(200, 0, -1):
            row = commented_row(n)
            client.issues.append(issue(sync.public_snapshot('issue', row), n))
            if n <= 120:
                row['closed'] = True
            client.rows['issues'].append(row)
        self.assertEqual(sync.synchronize(client)['updated'], 120)
        self.assertLessEqual(client.requests, 450)

    def test_new_and_existing_sources_converge_across_the_old_200_boundary(self):
        for count in (199, 200, 201, 262):
            with self.subTest(count=count):
                client = PublicClient()
                client.rows['issues'] = [dict(record(), number=n) for n in range(1, count + 1)]
                for row in client.rows['issues'][:min(200, count - 1)]:
                    snap = sync.public_snapshot('issue', row)
                    client.issues.append(issue(snap, row['number']))
                    row['body'] += '\nEdited after the first mirror.'
                for _ in range(9):
                    client.requests = 0
                    sync.synchronize(client)
                    self.assertLessEqual(client.requests, 450)
                mirrors = sync.mirror_index(client.issues)
                self.assertEqual(len(mirrors), count)
                for row in client.rows['issues']:
                    snap = sync.public_snapshot('issue', row)
                    self.assertEqual(sync.parse_issue(mirrors[snap['id']]['body']), snap)
                client.writes.clear()
                client.requests = 0
                result = sync.synchronize(client)
                self.assertEqual((result['created'], result['updated']), (0, 0))

    def test_199_sources_with_split_comments_converge_within_each_request_budget(self):
        for heavy_count in (61, 62):
            with self.subTest(heavy_count=heavy_count):
                client = PublicClient()
                client.rows['issues'] = [dict(record(), number=n) for n in range(1, 200)]
                long_comment = 'x' * 21_000
                for row in client.rows['issues'][:heavy_count]:
                    template = commented_row(row['number'])['comments']['nodes'][0]
                    row['comments'] = connection([
                        dict(template, id=f"{row['number']}-{i}", body=long_comment) for i in range(100)
                    ])
                request = client.request
                split_responses = 0

                def bounded(url, method='GET', data=None, headers=None):
                    nonlocal split_responses
                    self.assertLess(client.requests, 450)
                    response = request(url, method, data, headers)
                    if url == sync.GRAPHQL and len(sync.canonical(response[0])) > sync.MAX_RESPONSE:
                        split_responses += 1
                        raise sync.ResponseTooLarge()
                    return response

                with patch.object(client, 'request', side_effect=bounded):
                    for _ in range(6):
                        client.requests = 0
                        existing = len(sync.mirror_index(client.issues))
                        client.writes.clear()
                        result = sync.synchronize(client)
                        self.assertLessEqual(client.requests, 450)
                        checkpoint = [write for write in client.writes
                                      if (write[2].get('body') or '').startswith(sync.SCAN_MARKER)]
                        self.assertEqual(result['checkpoint_writes'], len(checkpoint))
                        if existing == 199:
                            self.assertEqual((result['created'], result['updated']), (0, 0))
                            self.assertEqual(result['checkpoint_writes'], 1)
                            break
                        self.assertGreater(result['created'], 0)
                        self.assertEqual(result['created'], len(client.writes) - len(checkpoint))
                    snapshots = [sync.parse_issue(row['body']) for row in sync.mirror_index(client.issues).values()]
                    self.assertEqual(sorted(snapshot['number'] for snapshot in snapshots), list(range(1, 200)))
                    by_number = {snapshot['number']: snapshot for snapshot in snapshots}
                    for index in (0, heavy_count - 1, 198):
                        source = client.rows['issues'][index]
                        self.assertEqual(by_number[source['number']], sync.public_snapshot('issue', source))
                    self.assertGreaterEqual(split_responses, heavy_count)

    def test_private_issue_pages_split_at_the_same_offset_after_a_large_response(self):
        client = PublicClient()
        client.issues = [issue(sync.public_snapshot('issue', dict(record(), number=n)), n) for n in range(1, 224)]
        request = client.request

        def oversized(url, method='GET', data=None, headers=None):
            if '/issues?' in url and 'per_page=100&page=2' in url:
                client.requests += 1
                raise sync.ResponseTooLarge()
            return request(url, method, data, headers)

        with patch.object(client, 'request', side_effect=oversized):
            listed = sync.list_issues(client)
        self.assertEqual([row['number'] for row in listed], list(range(1, 224)))
        self.assertEqual(client.requests, 5)

    def test_lifecycle_windows_reach_201_open_mirrors_within_each_request_budget(self):
        import feedback_lifecycle as life

        client = PublicClient()
        client.rows['issues'] = [dict(record(), number=n) for n in range(1, 202)]
        for row in client.rows['issues']:
            entry = issue(sync.public_snapshot('issue', row), row['number'])
            client.issues.append(dict(entry, state='open', labels=[{'name': sync.LABEL}]))
        request = client.request

        def answer(url, method='GET', data=None, headers=None):
            if '/comments?' in url:
                client.requests += 1
                return [], {}
            return request(url, method, data, headers)

        with patch.object(client, 'request', side_effect=answer):
            for _ in range(5):
                client.requests = 0
                client.writes.clear()
                result = life.reconcile(client)
                self.assertEqual(result['checkpoint_writes'], 1)
                self.assertEqual(result['updated'], len(client.writes) - 1)
                self.assertLessEqual(client.requests, 450)
        mirrors = sync.mirror_index(client.issues)
        self.assertEqual(len(mirrors), 201)
        for row in mirrors.values():
            self.assertEqual(set(row['labels']), {sync.LABEL, 'feedback:needs-review'})
        for row in client.issues:
            if row['number'] > 50:
                row['state'] = 'closed'
        client.requests = 0
        with patch.object(client, 'request', side_effect=answer):
            result = life.reconcile(client)
        self.assertEqual(result['unscanned_existing'], 5)
        self.assertEqual(result['updated'], 0)
        self.assertEqual(result['checkpoint_writes'], 1)

    def test_replay_after_lost_checkpoint_write_keeps_one_mirror_per_source(self):
        client = PublicClient()
        client.rows['issues'] = [dict(record(), number=n) for n in range(1, 202)]
        for row in client.rows['issues'][:200]:
            client.issues.append(issue(sync.public_snapshot('issue', row), row['number']))
        with patch.object(sync, 'record_checkpoint', side_effect=RuntimeError('checkpoint response lost')):
            with self.assertRaisesRegex(RuntimeError, 'checkpoint response lost'):
                sync.synchronize(client)
        self.assertEqual(len(sync.mirror_index(client.issues)), 201)
        client.requests = 0
        self.assertEqual(sync.synchronize(client)['created'], 0)
        self.assertEqual(len(sync.mirror_index(client.issues)), 201)

    def test_window_stops_at_read_budget_and_resumes_from_last_completed_source(self):
        client = PublicClient()
        client.rows['issues'] = [dict(record(), number=n) for n in range(1, 202)]
        for row in client.rows['issues'][:200]:
            client.issues.append(issue(sync.public_snapshot('issue', row), row['number']))
        with patch.object(sync, 'MAX_REQUESTS', 110):
            first = sync.synchronize(client)
            self.assertEqual(first['created'], 1)
            self.assertGreater(first['unscanned_existing'], 100)
            self.assertLessEqual(client.requests, 110)
            _, cursors = sync.scan_checkpoint(client.issues)
            self.assertEqual(cursors['mirror'], 200 - first['unscanned_existing'])
            client.requests = 0
            client.lookups.clear()
            self.assertEqual(sync.synchronize(client)['created'], 0)
            self.assertEqual(client.lookups[0], ('issue', cursors['mirror'] + 1))
            self.assertLessEqual(client.requests, 110)

    def test_duplicate_listing_in_later_page_stops_without_creating_duplicate_mirrors(self):
        client = PublicClient()
        client.rows['issues'] = [dict(record(), number=n) for n in range(1, 202)]
        client.rows['issues'].append(dict(record(), number=199))
        with self.assertRaisesRegex(ValueError, 'Duplicate public listing'):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])
        client.rows['issues'].pop()
        client.requests = 0
        self.assertEqual(sync.synchronize(client)['created'], 50)
        self.assertEqual(len(sync.mirror_index(client.issues)), 50)

    def test_creates_use_budget_remaining_after_updates_and_label_reserve(self):
        client = PublicClient()
        client.rows["issues"] = []
        for number in range(1, 181):
            row = commented_row(number)
            if number <= 130:
                client.issues.append(issue(sync.public_snapshot("issue", row), number))
                row["closed"] = True
            client.rows["issues"].append(row)

        result = sync.synchronize(client)

        self.assertEqual(result["updated"], 130)
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["deferred_updates"], 0)
        self.assertEqual(result["deferred_creates"], 48)
        self.assertEqual(result["issues"], list(range(1, 133)))
        self.assertEqual(client.requests, 449)

    def test_bulk_deletions_fit_remaining_budget_and_converge(self):
        for count in (111, 112):
            client = PublicClient()
            client.rows['issues'] = []
            for n in range(count, 0, -1):
                client.issues.append(issue(sync.public_snapshot('issue', commented_row(n)), n))
            remaining = count
            while remaining:
                client.requests = 0
                result = sync.synchronize(client)
                self.assertGreater(result['updated'], 0)
                if count == 112 and remaining == count:
                    self.assertGreater(result['deferred_updates'], 0)
                start = count - remaining + 1
                self.assertEqual(result['issues'], list(range(start, start + result['updated'])))
                remaining -= result['updated']
                self.assertEqual(result['deferred_updates'], remaining)
                self.assertLessEqual(client.requests, 450)

    def test_lifecycle_ignores_closed_mirrors_and_rechecks_only_close_candidates(self):
        import feedback_lifecycle as life

        client = PublicClient()
        client.rows['issues'] = [commented_row(n) for n in range(1, 122)]
        for row in client.rows['issues']:
            snap = sync.public_snapshot('issue', row)
            client.issues.append(
                dict(issue(snap, row['number']), state='closed', labels=[{'name': sync.LABEL}])
            )
        client.issues[-2].update(
            state='open', labels=[{'name': sync.LABEL}, {'name': 'feedback:needs-review'}]
        )
        client.issues[-1]['state'] = 'open'
        snap = sync.parse_issue(client.issues[-1]['body'])
        pr = {
            'user': client.issues[-1]['user'],
            'body': f'<!-- book-feedback-fix:121:{sync.fingerprint(snap)} -->\n',
            'base': {'ref': 'main'},
            'head': {'ref': 'continuous-ai/fix'},
            'merged_at': 'now',
            'merge_commit_sha': 'a' * 40,
        }
        request = client.request

        def published(url, *args):
            if url.endswith('/comments?per_page=100'):
                return [], {}
            if '/pulls?' in url:
                return [pr], {}
            if url == sync.RELEASE:
                return {'source_commit': 'a' * 40}, {}
            if '/compare/' in url:
                return {'status': 'identical'}, {}
            return request(url, *args)

        with patch.object(client, 'request', side_effect=published):
            self.assertEqual(life.reconcile(client)['planned'], 1)
        self.assertEqual(client.lookups, [('issue', 120), ('issue', 121), ('issue', 121)])
        self.assertEqual(client.issues[-1]['state'], 'closed')

    def test_oversize_fallback_retries_missing_comment_on_next_scan(self):
        client = PublicClient()
        client.rows['issues'] = [commented_row(1), commented_row(2)]
        request = client.request

        def deletion(url, method='GET', data=None):
            if data and data.get('query') == sync.LOOKUP_QUERIES['issue'] and data['variables']['n'] == 2:
                raise sync.ResponseTooLarge()
            if data and data.get('query') == sync.COMMENT_QUERY:
                client.rows['issues'][1]['comments'] = connection([])
                return {'data': {'nodes': [None]}}, {}
            return request(url, method, data)

        with (
            patch.object(client, 'request', side_effect=deletion),
            self.assertRaisesRegex(ValueError, 'comments changed'),
        ):
            sync.synchronize(client)
        self.assertEqual(client.writes, [])
        self.assertEqual(sync.synchronize(client)['created'], 2)

    def test_all_changed_sources_are_validated_before_patch_batch(self):
        client = PublicClient()
        sources, mirrors = [], {}
        for n in range(1, 4):
            snap = sync.public_snapshot('issue', commented_row(n))
            mirror = issue(snap, n)
            mirrors[snap['id']] = mirror
            client.issues.append(mirror)
            sources.append({**snap, 'body': 'edited'})
        with patch.object(sync, 'MAX_UPDATED_MIRRORS', 2):
            invalid = dict(sources[-1], status='invalid')
            with self.assertRaises(ValueError):
                sync.apply_snapshots(client, [*sources[:-1], invalid], mirrors)
            self.assertEqual(client.writes, [])
            result = sync.apply_snapshots(client, reversed(sources), mirrors)
            self.assertEqual(
                (result['updated'], result['issues'], result['deferred_updates']), (2, [1, 2], 1)
            )

    def test_oversize_retry_observes_empty_or_removed_thread(self):
        for removed in (False, True):
            client = PublicClient()
            request = client.request

            def smaller(url, method='GET', data=None):
                if data and data.get('query') == sync.LOOKUP_QUERIES['issue']:
                    if removed:
                        client.rows['issues'].clear()
                    raise sync.ResponseTooLarge()
                if data:
                    self.assertNotEqual(data.get('query'), sync.COMMENT_QUERY)
                return request(url, method, data)

            with self.subTest(removed=removed), patch.object(client, 'request', side_effect=smaller):
                if removed:
                    with self.assertRaisesRegex(ValueError, 'Listed source disappeared'):
                        sync.synchronize(client)
                    self.assertEqual(client.writes, [])
                else:
                    self.assertEqual(sync.synchronize(client)['created'], 1)
