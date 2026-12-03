import copy
import hashlib
import itertools
import json
import sys
from http.client import IncompleteRead
from pathlib import Path
import unittest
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
            relation = self.relations[url[-40:]]
            if isinstance(relation, Exception):
                raise relation
            return {'status': relation}, {}
        return super().request(url, method, data, headers)

class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.source = snapshot()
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
                self.assertEqual(life.reconcile(client), {'planned': 1})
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
                        b'{', b'{"source_commit":"first","source_commit":"second"}', [], {},
                        {'source_commit': MERGE, 'other': 1}, {'source_commit': None},
                        {'source_commit': 'g' * 40}, {'source_commit': MERGE + '\n'}):
            with self.subTest(release=release):
                client = PublicationClient(self.source, self.pr, NEW)
                client.release = release
                self.assert_publication_unavailable(client)
                self.assertEqual(client.publication_reads, [PAGES + '/release.json'] * 2)

    def test_unknown_published_sha_404_keeps_awaiting(self):
        client = PublicationClient(self.source, self.pr, NEW)
        client.relations[NEW] = HTTPError(sync.API, 404, 'Not Found', {}, None)
        self.assert_publication_unavailable(client)

    def assert_publication_unavailable(self, client):
        mirrors = copy.deepcopy(client.issues)
        for labelled_awaiting in (False, True):
            client.issues = copy.deepcopy(mirrors)
            client.writes.clear()
            if labelled_awaiting:
                client.issues[0]['labels'].append({'name': 'feedback:awaiting-publication'})
            with self.subTest(labelled_awaiting=labelled_awaiting):
                original = copy.deepcopy(client.issues)
                self.assertEqual(life.reconcile(client), {'planned': 0})
                self.assertEqual(client.writes, [])
                self.assertEqual(client.issues, original)

    def test_other_http_errors_abort_before_any_planned_write(self):
        for failing_request in ('Pages', 'compare'):
            with self.subTest(failing_request=failing_request):
                deleted = {'schema_version': 1, 'id': identifier(42), 'updated_at': DELETED,
                           'deleted_at': DELETED, 'replies': []}
                client = PublicationClient(self.source, self.pr, NEW)
                client.snapshots.insert(0, deleted)
                mirror = issue(deleted, number=1)
                mirror.update(state='open', labels=[{'name': sync.LABEL}])
                client.issues.insert(0, mirror)
                error = HTTPError(sync.API, 403, 'Forbidden', {}, None)
                if failing_request == 'Pages':
                    client.release = error
                else:
                    client.relations[NEW] = error
                with self.assertRaises(HTTPError) as caught:
                    life.reconcile(client)
                self.assertIs(caught.exception, error)
                self.assertEqual(client.writes, [])

    def test_eight_closed_mirrors_without_bot_prs_plan_no_writes(self):
        client = PublicationClient(self.source, self.pr, NEW)
        client.prs = []
        client.issues = [issue({**self.source, 'id': identifier(n)}, number=n) for n in (1, 3, 4, 5, 9, 10, 11, 12)]
        for mirror in client.issues:
            state = 'applied' if mirror['number'] in (11, 12) else 'source-deleted'
            mirror['labels'] = [{'name': sync.LABEL}, {'name': 'feedback:' + state}]
        self.assertEqual(life.reconcile(client), {'planned': 0})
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
            sync.synchronize(client)
            self.assertEqual(client.issues[0]['state'], 'open' if managed else 'closed')

if __name__ == '__main__': unittest.main()
