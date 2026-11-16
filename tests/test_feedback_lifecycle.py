import copy
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import feedback_lifecycle as life
import sync_feedback as sync
from test_feedback_ai import snapshot, BOT

class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.source = snapshot()
        self.issue = {'number': 7}
        self.pr = {'user': BOT, 'body': '<!-- book-feedback-fix:7:' + sync.fingerprint(self.source) + ' -->\nreport',
                   'base': {'ref': 'main'}, 'head': {'ref': 'continuous-ai/123'}, 'state': 'closed', 'merged_at': '2026-11-16', 'merge_commit_sha':'a'*40}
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
