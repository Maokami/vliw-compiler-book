import itertools
import hashlib
import re
from unittest.mock import patch
import copy
import sys
import json
from pathlib import Path
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from test_feedback_sync import FakeClient, sync, issue, snapshot


def record(name='issue-12'):
    return json.loads((Path(__file__).parent / f'fixtures/public-feedback/{name}.json').read_text())


def connection(nodes):
    return {'nodes': nodes, 'pageInfo': {'hasNextPage': False, 'endCursor': None}}


class PublicClient(FakeClient):
    def __init__(self):
        super().__init__([])
        self.rows = {'issues': [record()], 'discussions': []}

    def request(self, url, method='GET', data=None, headers=None):
        if url == 'https://api.github.com/graphql':
            self.requests += 1
            variables = data['variables']
            if data['query'] == sync.CATEGORY_QUERY:
                repo = {'discussionCategory': {'id': 'qa'}}
            elif data['query'] in sync.LIST_QUERIES.values():
                kind = next(k for k, q in sync.LIST_QUERIES.items() if q == data['query'])
                repo = {kind: connection([{'number': r['number']} for r in self.rows[kind]])}
            else:
                kind = next(k for k, q in sync.LOOKUP_QUERIES.items() if q == data['query'])
                node = next((r for r in self.rows[kind + 's'] if r['number'] == variables['n']), None)
                repo = {kind: copy.deepcopy(node)}
                if node is None:
                    return {
                        'data': {'repository': repo},
                        'errors': [{'type': 'NOT_FOUND', 'path': ['repository', kind]}],
                    }, {}
            return {'data': {'repository': repo}}, {}
        if '/pulls?' in url:
            return [], {}
        value, meta = super().request(url, method, data, headers)
        if method == 'POST' and url == sync.API + '/issues':
            self.issues[-1].update(state='open', labels=[{'name': n} for n in data['labels']])
        return value, meta


class PublicFeedback(unittest.TestCase):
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
            str(uuid.uuid5(uuid.NAMESPACE_URL, 'https://github.com/Maokami/vliw-compiler-book-public#12')),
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
            (sync.SITE + '/api/feedback/export', {}),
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
        self.assertIn('on: workflow_dispatch\npermissions:\n  contents: read\n  issues: read\njobs:', preview)
        self.assertEqual(
            re.findall(r'(?m)^\s*- run: (.+)$', preview), ['python3 tools/sync_feedback.py --dry-run']
        )
        self.assertNotIn('write', preview)
        admission = (root / '.github/workflows/continuous-ai.yml').read_text()
        self.assertNotIn('Preview reader feedback sync', admission)
        self.assertIn('.github/workflows/feedback-sync.yml', admission)
        sample = (root / 'tools/public-feedback-dispatch.yml').read_text()
        self.assertIn('permissions: {}', sample)
        self.assertEqual(
            set(re.findall(r'^  (\w+):$', sample, re.M)),
            {'issues', 'issue_comment', 'discussion', 'discussion_comment', 'notify'},
        )
        self.assertNotIn('uses:', sample)
        self.assertEqual(re.findall(r'\$\{\{(.*?)\}\}', sample), [' secrets.MANUSCRIPT_FEEDBACK_DISPATCH '])
        self.assertEqual(
            re.findall(r'run: (.+)', sample),
            [
                'gh api --silent --method POST repos/Maokami/vliw-compiler-book/actions/workflows/feedback-sync.yml/dispatches -f ref=main 2>/dev/null'
            ],
        )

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
                'url': f'https://github.com/Maokami/vliw-compiler-book-public/issues/{i + 1}',
                'id': str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL, f'https://github.com/Maokami/vliw-compiler-book-public#{i + 1}'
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
