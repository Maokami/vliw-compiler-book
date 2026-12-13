import copy
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import resolve_feedback as manual
import sync_feedback as sync
from test_feedback_public import record as public_issue
from test_feedback_sync import FakeClient, issue

PAGES = 'https://maokami.github.io/vliw-compiler-book'

class Resolution(unittest.TestCase):
    def setUp(self):
        self.snapshot=sync.public_snapshot('issue',public_issue());self.html='<article><p>실제로 검토한 본문</p></article>'
        stub = patch.object(sync,'public_sources', side_effect=lambda c, _: {s['id']:s for s in c.snapshots})
        stub.start()
        self.addCleanup(stub.stop)
        self.record={'issue':11,'fingerprint':sync.fingerprint(self.snapshot),'applied_commit':'a'*40,'reviewed_commit':'b'*40,'pages':{'index.html':manual.article_hash(self.html)},'summary':'여덟 시기를 비교하는 도식을 실제 공개판에서 확인했다.'}
    def verify(self,**kw):
        data=dict(record=self.record,snapshot=self.snapshot,published={'source_commit':'c'*40},local_articles={'index.html':self.html},published_articles={'index.html':self.html},is_ancestor=lambda a,b:True);data.update(kw);return manual.verify(**data)
    def test_reviewed_git_and_live_publication_are_both_required(self):
        self.verify()
        for changes in (
            {'is_ancestor': lambda a, b: False},
            {'is_ancestor': lambda a, b: b == self.record['reviewed_commit']},
            {'published': {'source_commit': 'c' * 40, 'another': True}},
            {'local_articles': {'index.html': '<article>검토하지 않은 본문</article>'}},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    self.verify(**changes)

    def test_published_article_hash_mismatch_identifies_the_comparison(self):
        with self.assertRaisesRegex(ValueError, "^Article at the published commit differs from the reviewed hash$"):
            self.verify(published_articles={"index.html": "<article>다른 판</article>"})

    def test_manual_resolution_uses_pages_release_and_git_article(self):
        published = 'c' * 40
        mirror = issue(self.snapshot, number=11)
        mirror.update(state='open', labels=[{'name': sync.LABEL}])

        class Client(FakeClient):
            def request(self, url, method='GET', data=None, headers=None):
                if url == sync.API + '/collaborators/Maokami/permission':
                    return {'permission': 'admin'}, {}
                if url == sync.API + '/commits/main':
                    return {'sha': published}, {}
                if url == PAGES + '/release.json':
                    return {'source_commit': self.releases.pop(0)}, {}
                if url == sync.API + '/issues/11/comments' and method == 'POST':
                    self.writes.append((url, method, data, headers))
                    return {}, {}
                return super().request(url, method, data, headers)

        def git(*args, **kwargs):
            return {
                ('rev-parse', 'HEAD'): published,
                ('diff-tree', '--no-commit-id', '--name-only', '-r', 'a' * 40): 'course/index.html',
                ('show', 'b' * 40 + ':course/index.html'): self.html,
                ('show', published + ':course/index.html'): self.html,
            }[args]

        identity = {'type': 'User', 'login': 'Maokami'}
        with patch.object(manual, 'git', side_effect=git) as read_git, patch.object(manual, 'ancestor', return_value=True):
            client = Client([self.snapshot], [mirror])
            client.releases = [published]
            result = manual.complete(client, self.record, identity)
            self.assertEqual(result, {'issue': 11, 'state': 'verified-published', 'changed': False, 'published_commit': published})
            read_git.assert_any_call('show', published + ':course/index.html', stderr=subprocess.DEVNULL)
            self.assertEqual(client.releases, [])
            self.assertEqual(client.writes, [])

            client.releases = [published, 'd' * 40]
            with self.assertRaisesRegex(ValueError, 'Publication changed'):
                manual.complete(client, self.record, identity, apply=True)
            self.assertEqual(client.writes, [])

            client.releases = [published, published]
            result = manual.complete(client, self.record, identity, apply=True)
            self.assertEqual(result, {'issue': 11, 'state': 'applied', 'changed': True, 'published_commit': published})
            self.assertEqual(client.releases, [])
            comment, update = client.writes
            self.assertEqual(comment[:2], (sync.API + '/issues/11/comments', 'POST'))
            self.assertIn('Verified public edition: ' + PAGES + '/course/index.html (source_commit ' + published + ')\n', comment[2]['body'])
            self.assertEqual(update[:3], (sync.API + '/issues/11', 'PATCH', {
                'labels': [sync.LABEL, 'feedback:applied'], 'state': 'closed', 'state_reason': 'completed',
            }))

    def test_missing_published_commit_or_page_stops_with_recovery_message(self):
        git = manual.git
        head = git('rev-parse', 'HEAD')
        page = 'ch99-missing.html'
        record = {**self.record, 'pages': {page: manual.article_hash(self.html)}}
        mirror = issue(self.snapshot, number=11)
        mirror.update(state='open', labels=[{'name': sync.LABEL}])

        class Client(FakeClient):
            def request(self, url, method='GET', data=None, headers=None):
                if url.endswith('/permission'):
                    return {'permission': 'admin'}, {}
                if url == sync.API + '/commits/main':
                    return {'sha': head}, {}
                if url == PAGES + '/release.json':
                    return {'source_commit': self.published}, {}
                return super().request(url, method, data, headers)

        def git_with_reviewed_record(*args, **kwargs):
            if args[0] == 'diff-tree':
                return 'course/' + page
            if args == ('show', record['reviewed_commit'] + ':course/' + page):
                return self.html
            return git(*args, **kwargs)

        for published in ('f' * 40, head):
            with self.subTest(published=published), patch.object(manual, 'git', side_effect=git_with_reviewed_record):
                client = Client([self.snapshot], [mirror])
                client.published = published
                with self.assertRaisesRegex(ValueError, r'Published article .*Fetch current main.*reviewed page'):
                    manual.complete(client, record, {'type': 'User', 'login': 'Maokami'}, apply=True)
                self.assertEqual(client.writes, [])

    def test_cli_prints_recovery_message_without_traceback(self):
        message = 'Published article is unavailable. Fetch current main and verify the reviewed page.'
        with patch.object(sys, 'argv', ['resolve_feedback.py', '--issue', '11']), \
                patch.object(manual, 'git', side_effect=['main', 'main', '', sync.canonical({
                    'schema_version': 1, 'resolutions': [self.record],
                }).decode()]), \
                patch.dict(manual.os.environ, {'GH_TOKEN': 'synthetic-token'}), \
                patch.object(manual.subprocess, 'check_output', return_value='{}'), \
                patch.object(manual, 'complete', side_effect=ValueError(message)):
            with self.assertRaises(SystemExit) as caught:
                manual.main()
        self.assertEqual(caught.exception.code, message)
        self.assertTrue(caught.exception.__suppress_context__)

    def test_changed_opinion_or_reply_requires_new_review(self):
        changed=copy.deepcopy(self.snapshot);changed['body']='changed'
        with self.assertRaises(ValueError):self.verify(snapshot=changed)
        changed=copy.deepcopy(self.snapshot);changed['replies'].append({'id':'other','body':'새 답글'})
        with self.assertRaises(ValueError):self.verify(snapshot=changed)
    def test_deleted_source_does_not_discard_other_readers_replies(self):
        deleted={**self.snapshot,'deleted_at':'now','replies':[{'body':'남아 있는 답글','deleted_at':None}]}
        with self.assertRaises(ValueError):self.verify(snapshot=deleted)
    def test_bot_credentials_and_unstructured_approval_are_rejected(self):
        with self.assertRaises(ValueError):manual.complete(None,self.record,{'type':'Bot','login':'github-actions[bot]'},True)
        for record in [{'issue':11,'summary':'AI says applied'},{**self.record,'url':'https://arbitrary.invalid'}]:
            with self.assertRaises(ValueError):manual.validate(record)
    def test_manually_closed_issue_is_preserved(self):
        from test_feedback_sync import issue, snapshot
        mirror=issue(snapshot(),number=11)
        class Client:
            def __init__(self):self.writes=[]
            def request(self,url,method='GET',data=None):
                self.writes.extend([method] if method!='GET' else [])
                return ({'permission':'admin'} if url.endswith('/permission') else mirror),{}
        client=Client()
        self.assertEqual(manual.complete(client,self.record,{'type':'User','login':'Maokami'},True)['state'],'already-closed')
        self.assertEqual(client.writes,[])
    def test_paths_cannot_escape_the_reviewed_course(self):
        self.assertTrue(manual.PAGE.fullmatch('apC-regions.html'))
        self.assertFalse(manual.PAGE.fullmatch('../../private.html'))
class PublicationEvidence(unittest.TestCase):
    def test_release_json_is_the_only_pages_read(self):
        class Response:
            status = 200
            headers = {}

            def __init__(self, url):
                self.url = url

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def geturl(self):
                return self.url

            def read(self, *args):
                return b'{}'

        class Opener:
            def __init__(self):
                self.requests = []

            def open(self, request, **options):
                self.requests.append(request)
                return Response(request.full_url)

        opener = Opener()
        client = sync.Client('synthetic-token', opener=opener)
        release = PAGES + '/release.json'
        allowed = (release, release + '?v=123')
        for url in allowed:
            client.request(url)
        for url, method in (
            (release, 'POST'), (release, 'PATCH'), (release, 'HEAD'),
            (release + '?v=', 'GET'), (release + '?v=one', 'GET'),
            (release + '?v=12&other=3', 'GET'), (release + '?commit=' + 'a' * 40, 'GET'),
            (release + '#anchor', 'GET'), (PAGES + '/course/index.html', 'GET'),
            ('https://archive.example' + '/api/feedback/export', 'GET'),
            ('https://archive.example' + '/api/content/status', 'GET'),
            ('https://archive.example' + '/api/content/version?page=index.html', 'GET'),
        ):
            with self.subTest(url=url, method=method):
                with self.assertRaises(ValueError):
                    client.request(url, method)
        self.assertEqual([request.full_url for request in opener.requests], list(allowed))
        for request in opener.requests:
            self.assertEqual(request.get_method(), 'GET')
            self.assertFalse(request.has_header('Authorization'))


if __name__ == '__main__':
    unittest.main()
