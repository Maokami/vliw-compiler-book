import copy
import hashlib
import itertools
import json
import sys
from http.client import IncompleteRead
from pathlib import Path
import unittest
from unittest.mock import patch
from test_feedback_public import record
from urllib.error import HTTPError, URLError
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import feedback_lifecycle as life
import sync_feedback as sync
from test_feedback_ai import snapshot, BOT
from test_feedback_sync import DELETED, FakeClient, identifier, issue

PAGES = 'https://maokami.github.io/vliw-compiler-book-public'
MERGE = 'a' * 40
OLD = 'b' * 40
NEW = 'c' * 40
ANCESTORS = {OLD: {OLD}, MERGE: {OLD, MERGE}, NEW: {OLD, MERGE, NEW}}


def ref_fingerprint(source):
    if source['schema_version'] == 2:
        source = {k:v for k,v in source.items() if k!='status'}
    data = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def ref_classify(source, fixes, published):
    # C3 reference model. Fixes are (fingerprint, PR state, merge SHA) of authenticated bot PRs.
    if source.get('deleted_at'):
        return ('needs-maintainer', False) if any(not r.get('deleted_at') for r in source['replies']) else ('source-deleted', True)
    matched = [fix for fix in fixes if fix[0] == ref_fingerprint(source)]
    merged = [fix for fix in matched if fix[1] == 'merged']
    if merged:
        if any(fix[2] in ANCESTORS.get(published, ()) for fix in merged):
            return 'applied', True
        return 'awaiting-publication', False
    return ('pr-open', False) if any(fix[1] == 'open' for fix in matched) else ('needs-review', False)


class PublicationClient(FakeClient):
    def __init__(self, source, pr, published):
        mirror = issue(source, number=7)
        mirror.update(state='open', labels=[{'name': sync.LABEL}, {'name': 'human-label'}])
        super().__init__([source], [mirror])
        self.prs = [pr]
        self.release = {'source_commit': published}
        self.relations = {OLD: 'behind', MERGE: 'identical', NEW: 'ahead'}
        self.publication_reads = []

    def request(self, url, method='GET', data=None, headers=None):
        if '/pulls?' in url:
            return self.prs, {}
        if url == PAGES + '/release.json':
            self.publication_reads.append(url)
            if isinstance(self.release, Exception):
                raise self.release
            return sync.load_json(self.release) if isinstance(self.release, bytes) else self.release, {}
        if url.startswith(sync.API + '/compare/'):
            self.publication_reads.append(url)
            commits = url.rsplit('/', 1)[1]
            relation = self.relations[commits] if commits in self.relations else self.relations[url[-40:]]
            if isinstance(relation, Exception):
                raise relation
            return {'status': relation}, {}
        return super().request(url, method, data, headers)

class Lifecycle(unittest.TestCase):
    def setUp(self):
        def collect_requested(client, mirrors, listed):
            numbers = {mirror["number"] for mirror in mirrors} | listed.keys()
            return {source["id"]: source for source in client.snapshots if source.get("number") in numbers}

        stub = patch.object(sync, "collect_sources", side_effect=collect_requested)
        stub.start()
        self.addCleanup(stub.stop)
        self.source = sync.public_snapshot('issue', record())
        self.issue = {'number': 7}
        self.pr = {'user': BOT, 'body': '<!-- book-feedback-fix:7:' + sync.fingerprint(self.source) + ' -->\nreport',
                   'base': {'ref': 'main'}, 'head': {'ref': 'continuous-ai/123'}, 'state': 'closed', 'merged_at': '2026-11-16', 'merge_commit_sha':'a'*40}
    def test_merged_fix_awaits_until_pages_release_contains_merge(self):
        for published, state, closed in (
            (OLD, 'awaiting-publication', False),
            (MERGE, 'applied', True),
            (NEW, 'applied', True),
        ):
            with self.subTest(published=published):
                client = PublicationClient(self.source, self.pr, published)
                self.assertEqual(life.reconcile(client), {'planned': 1, 'updated': 1, 'checkpoint_writes': 0, 'release_unreadable': 0, 'compare_missing': 0, 'deferred_deletions': 0})
                self.assertEqual(client.issues[0]['state'], 'closed' if closed else 'open')
                self.assertEqual(client.issues[0]['labels'], [sync.LABEL, 'human-label', 'feedback:' + state])
                self.assertEqual(client.publication_reads, [PAGES + '/release.json', sync.API + '/compare/' + MERGE + '...' + published])

    def test_classify_matches_reference_on_exhaustive_domain(self):
        domain = itertools.product(('none', 'open', 'closed', 'merged'), (False, True),
                                   (None, OLD, MERGE, NEW), (False, True))
        for pr_state, matches, published, deleted in domain:
            with self.subTest(pr_state=pr_state, matches=matches, published=published, deleted=deleted):
                source = ({'schema_version': 1, 'id': self.source['id'], 'updated_at': DELETED,
                           'deleted_at': DELETED, 'replies': []} if deleted else self.source)
                digest = ref_fingerprint(source) if matches else '0' * 64
                merge = MERGE if pr_state == 'merged' else None
                pr = {**self.pr, 'body': f'<!-- book-feedback-fix:7:{digest} -->\nreport',
                      'state': 'open' if pr_state == 'open' else 'closed',
                      'merged_at': 'now' if merge else None, 'merge_commit_sha': merge}
                prs = [] if pr_state == 'none' else [pr]
                fixes = [] if pr_state == 'none' else [(digest, pr_state, merge)]
                client = PublicationClient(source, pr, published)
                proven = {merge} if published and life.published_fix(client, pr, published) else set()
                self.assertEqual(life.classify(self.issue, source, prs, proven), ref_classify(source, fixes, published))

    def test_invalid_or_unreachable_release_keeps_awaiting(self):
        for release in (HTTPError(sync.RELEASE, 404, 'Not Found', {}, None), URLError('unreachable'), IncompleteRead(b'{'),
                        ValueError('Response exceeds limit'),
                        b'{', b'{"source_commit":"first","source_commit":"second"}', [], {},
                        {'source_commit': MERGE, 'other': 1}, {'source_commit': None},
                        {'source_commit': 'g' * 40}, {'source_commit': MERGE + '\n'},
                        {'source_commit': 'A' * 40}, {'source_commit': MERGE[:-1]}):
            with self.subTest(release=release):
                client = PublicationClient(self.source, self.pr, NEW)
                client.release = release
                self.assert_publication_unavailable(client, unreadable=1)
                self.assertEqual(client.publication_reads, [PAGES + '/release.json'] * 2)

    def test_unknown_published_sha_404_keeps_awaiting(self):
        client = PublicationClient(self.source, self.pr, NEW)
        client.relations[NEW] = HTTPError(sync.API, 404, 'Not Found', {}, None)
        client.prs.append({**self.pr, 'merge_commit_sha': 'd' * 40})
        self.assert_publication_unavailable(client, compare_missing=1)

    def test_release_commit_rejects_noncanonical_sha(self):
        for sha in ('A' * 40, MERGE[:-1]):
            with self.subTest(sha=sha), self.assertRaisesRegex(ValueError, 'Invalid public source commit'):
                life.release_commit({'source_commit': sha})

    def assert_publication_unavailable(self, client, unreadable=0, compare_missing=0):
        mirrors = copy.deepcopy(client.issues)
        for labelled_awaiting in (False, True):
            client.issues = copy.deepcopy(mirrors)
            client.writes.clear()
            if labelled_awaiting:
                client.issues[0]['labels'].append({'name': 'feedback:awaiting-publication'})
            with self.subTest(labelled_awaiting=labelled_awaiting):
                original = copy.deepcopy(client.issues)
                self.assertEqual(life.reconcile(client), {'planned': 0, 'updated': 0, 'checkpoint_writes': 0, 'release_unreadable': unreadable, 'compare_missing': compare_missing, 'deferred_deletions': 0})
                self.assertEqual(client.writes, [])
                self.assertEqual(client.issues, original)

    def test_pages_http_errors_skip_awaiting_issues_and_continue(self):
        for code in (301, 403, 503):
            with self.subTest(code=code):
                client = PublicationClient(self.source, self.pr, NEW)
                client.release = HTTPError(sync.RELEASE, code, 'Pages unavailable', {}, None)
                client.issues[0]['labels'].append({'name': 'feedback:awaiting-publication'})
                self.add_awaiting_mirror(client)
                awaiting = copy.deepcopy(client.issues)
                self.add_deleted_mirror(client)
                self.assertEqual(life.reconcile(client), {'planned': 1, 'updated': 1, 'checkpoint_writes': 0, 'release_unreadable': 2, 'compare_missing': 0, 'deferred_deletions': 0})
                self.assertEqual(client.publication_reads, [sync.RELEASE])
                self.assertEqual(client.issues[:2], awaiting)
                self.assertEqual([write[:2] for write in client.writes], [(sync.API + '/issues/1', 'PATCH')])
                self.assertEqual(client.issues[2]['state'], 'closed')

    def test_github_http_errors_abort_before_any_planned_write(self):
        client = PublicationClient(self.source, self.pr, NEW)
        self.add_deleted_mirror(client)
        client.issues.reverse()
        error = HTTPError(sync.API, 403, 'Forbidden', {}, None)
        client.relations[NEW] = error
        with self.assertRaises(HTTPError) as caught:
            life.reconcile(client)
        self.assertIs(caught.exception, error)
        self.assertEqual(client.writes, [])

    def test_compare_requests_count_toward_prewrite_budget(self):
        client = PublicationClient(self.source, self.pr, NEW)
        request = client.request

        def counted(url, *args):
            if '/compare/' in url:
                client.requests = sync.MAX_REQUESTS - 1
            return request(url, *args)

        with patch.object(client, 'request', side_effect=counted), self.assertRaisesRegex(ValueError, 'budget'):
            life.reconcile(client)
        self.assertEqual(client.writes, [])

    def test_close_rechecks_the_public_source_before_patching(self):
        client = PublicationClient(self.source, self.pr, NEW)
        before = {self.source['id']: self.source}
        after = {self.source['id']: {**self.source, 'body': 'reader edit'}}
        with patch.object(sync, 'collect_sources', side_effect=[before, after]):
            life.reconcile(client)
        self.assertEqual(client.writes, [])

    def test_dry_lifecycle_plans_without_closing(self):
        client = PublicationClient(self.source, self.pr, NEW)
        client.dry_run = True
        self.assertEqual(life.reconcile(client)['planned'], 1)
        self.assertEqual(client.writes, [])

    def test_reads_one_release_for_multiple_awaiting_issues(self):
        client = PublicationClient(self.source, self.pr, NEW)
        self.add_awaiting_mirror(client)
        life.reconcile(client)
        comparison = sync.API + '/compare/' + MERGE + '...' + NEW
        self.assertEqual(client.publication_reads, [sync.RELEASE, comparison, comparison])
        self.assertEqual([mirror['state'] for mirror in client.issues], ['closed', 'closed'])

    def test_any_matching_merged_fix_can_be_published_in_either_order(self):
        unpublished = {**self.pr, 'merge_commit_sha': 'd' * 40, 'head': {'ref': 'continuous-ai/456'}}
        for candidates in ([unpublished, self.pr], [self.pr, unpublished]):
            with self.subTest(first=candidates[0]['merge_commit_sha']):
                client = PublicationClient(self.source, self.pr, NEW)
                client.prs = candidates
                client.relations[unpublished['merge_commit_sha'] + '...' + NEW] = 'diverged'
                life.reconcile(client)
                self.assertEqual(client.issues[0]['state'], 'closed')
                self.assertIn('feedback:applied', client.issues[0]['labels'])

    def add_awaiting_mirror(self, client):
        source = {**self.source, **sync.identity('issue', 43)}
        mirror = issue(source, number=8)
        mirror.update(state='open', labels=[{'name': sync.LABEL}, {'name': 'feedback:awaiting-publication'}])
        client.snapshots.append(source)
        client.issues.append(mirror)
        client.prs.append({**self.pr, 'body': f'<!-- book-feedback-fix:8:{sync.fingerprint(source)} -->\nreport'})

    def add_deleted_mirror(self, client):
        deleted = dict(sync.identity('issue',42), status='missing', deleted_at='source-missing', replies=[])
        mirror = issue(deleted, number=1)
        mirror.update(state='open', labels=[{'name': sync.LABEL}])
        client.snapshots.append(deleted)
        client.issues.append(mirror)

    def test_eight_closed_mirrors_without_bot_prs_plan_no_writes(self):
        client = PublicationClient(self.source, self.pr, NEW)
        client.prs = []
        client.issues = [issue({**snapshot(), 'id': identifier(n)}, number=n) for n in (1, 3, 4, 5, 9, 10, 11, 12)]
        for mirror in client.issues:
            state = 'applied' if mirror['number'] in (11, 12) else 'source-deleted'
            mirror['labels'] = [{'name': sync.LABEL}, {'name': 'feedback:' + state}]
        self.assertEqual(life.reconcile(client), {'planned': 0, 'updated': 0, 'checkpoint_writes': 0, 'release_unreadable': 0, 'compare_missing': 0, 'deferred_deletions': 0})
        self.assertEqual(client.writes, [])
        self.assertEqual(client.publication_reads, [])
    def test_exact_merged_fix_closes(self):
        self.assertEqual(life.classify(self.issue,self.source,[self.pr],{'a'*40}), ('applied',True))
    def test_merge_without_verified_publication_stays_open(self):
        self.assertEqual(life.classify(self.issue,self.source,[self.pr]),('awaiting-publication',False))
    def test_changed_feedback_or_forged_pr_cannot_close(self):
        for change in [{'user':{'login':'reader','type':'User'}}, {'body':'Closes #7'}, {'base':{'ref':'other'}}, {'merged_at':None}]:
            with self.subTest(change=change):
                self.assertEqual(life.classify(self.issue,self.source,[{**self.pr,**change}]),('needs-review',False))
        self.source['body']='changed'
        self.assertEqual(life.classify(self.issue,self.source,[self.pr]),('needs-review',False))
    def test_open_pr_and_closed_unmerged_differ(self):
        self.pr.update(state='open', merged_at=None)
        self.assertEqual(life.classify(self.issue,self.source,[self.pr]),('pr-open',False))
    def test_only_trusted_bot_pr_authors_count_as_fixes(self):
        for login, account_type, expected in (
            ('github-actions[bot]', 'Bot', 'pr-open'),
            ('maokami-pl-textbook[bot]', 'Bot', 'pr-open'),
            ('maokami-pl-textbook[bot]', 'User', 'needs-review'),
            ('reader', 'User', 'needs-review'),
            ('other-app[bot]', 'Bot', 'needs-review'),
        ):
            with self.subTest(login=login, account_type=account_type):
                pr = {**self.pr, 'user': {'login': login, 'type': account_type}, 'state': 'open', 'merged_at': None}
                self.assertEqual(life.classify(self.issue, self.source, [pr]), (expected, False))

    def test_deleted_root_with_live_reply_is_preserved(self):
        self.source['deleted_at']='2026-11-16'
        self.assertEqual(life.classify(self.issue,self.source,[]),('source-deleted',True))
        self.source['replies']=[{'deleted_at':None}]
        self.assertEqual(life.classify(self.issue,self.source,[]),('needs-maintainer',False))

class SyncReopen(unittest.TestCase):
    def test_only_managed_closures_reopen_on_changed_live_source(self):
        from test_feedback_sync import FakeClient, snapshot, issue
        for managed in (False, True):
            old = snapshot(); new = copy.deepcopy(old); new['body'] = 'updated feedback'
            mirror = issue(old)
            if managed: mirror['labels'].append({'name':'feedback:applied'})
            client = FakeClient([new], [mirror])
            sync.apply_snapshots(client, [new], {old['id']:mirror})
            self.assertEqual(client.issues[0]['state'], 'open' if managed else 'closed')

if __name__ == '__main__': unittest.main()
