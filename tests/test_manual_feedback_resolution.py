import copy
import hashlib
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import resolve_feedback as manual
import sync_feedback as sync
from test_feedback_ai import snapshot

class Resolution(unittest.TestCase):
    def setUp(self):
        self.snapshot=snapshot();self.html='<article><p>실제로 검토한 본문</p></article>'
        self.record={'issue':11,'fingerprint':sync.fingerprint(self.snapshot),'applied_commit':'a'*40,'reviewed_commit':'b'*40,'pages':{'index.html':manual.article_hash(self.html)},'summary':'여덟 시기를 비교하는 도식을 실제 공개판에서 확인했다.'}
    def verify(self,**kw):
        data=dict(record=self.record,snapshot=self.snapshot,published={'source_commit':'c'*40},local_articles={'index.html':self.html},published_articles={'index.html':self.html},is_ancestor=lambda a,b:True);data.update(kw);return manual.verify(**data)
    def test_reviewed_git_and_live_publication_are_both_required(self):
        self.verify()
        for changes in [{'is_ancestor':lambda a,b:False},{'published_articles':{'index.html':'<article>다른 판</article>'}},{'local_articles':{'index.html':'<article>검토하지 않은 본문</article>'}}]:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):self.verify(**changes)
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
if __name__=='__main__':unittest.main()

class PublicationEvidence(unittest.TestCase):
    def test_merge_requires_actual_matching_public_article(self):
        import base64
        import feedback_lifecycle as life
        class Client:
            def __init__(self, relation='ahead', article='<article>reviewed</article>'):
                self.relation,self.article=relation,article
            def request(self,url):
                if url==manual.STATUS:return {'source_commit':'c'*40},{}
                if '/compare/' in url:return {'status':self.relation},{}
                if '/contents/' in url:return {'encoding':'base64','content':base64.b64encode(b'<article>reviewed</article>').decode()},{}
                return {'source_commit':'c'*40,'article':self.article},{}
        self.assertTrue(life.published_fix(Client(),{'merge_commit_sha':'a'*40},'index.html'))
        self.assertFalse(life.published_fix(Client('behind'),{'merge_commit_sha':'a'*40},'index.html'))
        self.assertFalse(life.published_fix(Client(article='<article>unreviewed</article>'),{'merge_commit_sha':'a'*40},'index.html'))
    def test_public_content_reads_never_receive_github_authorization(self):
        class Response:
            status=200;headers={}
            def __init__(self,url):self.url=url
            def __enter__(self):return self
            def __exit__(self,*a):pass
            def geturl(self):return self.url
            def read(self,*a):return b'{}'
        class Opener:
            def open(self,req,**kw):
                if 'Authorization' in req.headers:raise AssertionError('Credential sent to public content origin')
                return Response(req.full_url)
        client=sync.Client('synthetic-token',opener=Opener())
        client.request(manual.STATUS)
        client.request(manual.VERSION+'?page=index.html&version='+'a'*40)
        with self.assertRaises(ValueError):client.request(manual.STATUS,'POST',{})
