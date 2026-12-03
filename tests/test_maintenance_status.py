import json
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import maintenance_status as board
import sync_feedback as sync

NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
REPO = sync.REPOSITORY
HEAD, OLD = 'a' * 40, 'b' * 40
FRESH = '2026-12-03T11:00:00Z'
READER_TEXT = 'reader text @someone and #999'


def run(conclusion='success', updated=FRESH, number=90, status='completed'):
    return {'id': number, 'status': status, 'conclusion': conclusion, 'updated_at': updated}


def issue(number, title, labels, **fields):
    return {'number': number, 'title': title, 'labels': [{'name': name} for name in labels], **fields}


def mirror(number, source='discussion', *, status='open', state='open', label='feedback:needs-review'):
    fixture = json.loads((ROOT / 'tests/fixtures/public-feedback/discussion-12.json').read_text())
    snapshot = sync.public_snapshot('discussion', fixture)
    snapshot.update(sync.identity(source, number), kind='question' if source == 'discussion' else 'issue',
                    status=status, title=READER_TEXT, body=READER_TEXT)
    return issue(number + 100, READER_TEXT, [sync.LABEL, label], body=sync.render(snapshot), state=state,
                 user={'type': 'Bot', 'login': sync.BOT})


class FakeAPI:
    def __init__(self):
        self.issues = [issue(99, board.TITLE, [board.LABEL], body='old', state='closed')]
        self.labels = [{'name': board.LABEL}]
        self.prs = []
        self.release = HEAD
        self.commit_date = FRESH
        self.runs = {}
        self.answers = {}
        self.writes = []
        self.fail = None

    def check_read(self, path):
        if self.fail == path:
            raise RuntimeError('lookup failed')

    def get(self, path):
        self.check_read(path)
        if path == f'repos/{REPO}/commits/main':
            return {'sha': HEAD, 'commit': {'committer': {'date': self.commit_date}}}
        if '/runs?' in path:
            return {'workflow_runs': self.runs.get(path, [run()])}
        raise AssertionError(path)

    def pages(self, path):
        self.check_read(path)
        return {
            f'repos/{REPO}/issues?state=all': self.issues,
            f'repos/{REPO}/labels': self.labels,
            f'repos/{REPO}/pulls?state=open': self.prs,
        }[path]

    def write(self, path, method, data):
        self.writes.append((path, method, data))
        if path.endswith('/labels'):
            self.labels.append(data)
        elif method == 'POST':
            self.issues.append(issue(99, data['title'], data['labels'], body=data['body']))
        else:
            next(item for item in self.issues if item['number'] == 99)['body'] = data['body']

    def read_release(self):
        self.check_read('release')
        return self.release

    def discussion(self, number):
        self.check_read(f'discussion:{number}')
        return {'number': number, 'state': 'open', 'category': {'slug': 'q-a'},
                'answer_chosen_at': FRESH if self.answers[number] else None}


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeAPI()

    def refresh(self, **kwargs):
        return board.refresh(self.api, NOW, **kwargs)

    def test_renders_pr_head_mirrors_workflows_and_release(self):
        self.api.prs = [
            {'number': n, 'title': READER_TEXT, 'body': READER_TEXT, 'draft': n == 7,
             'user': {'type': kind}, 'head': {'sha': str(n) * 40}}
            for n, kind in [(7, 'Bot'), (3, 'User'), (5, 'User')]
        ]
        checks = [(7, [run('failure')]), (3, []), (5, [run(None, status='queued')])]
        for n, records in checks:
            path = (f'repos/{REPO}/actions/workflows/check.yml/runs'
                    f'?event=pull_request&head_sha={str(n) * 40}&per_page=1')
            self.api.runs[path] = records
        self.api.issues += [
            mirror(12), mirror(13), mirror(14, status='closed'), mirror(15, status='unlisted'),
            mirror(16, state='closed'),
            mirror(17, 'issue', state='closed', label='feedback:applied'),
            mirror(18, 'issue', label='feedback:needs-maintainer'),
            issue(101, READER_TEXT, [sync.LABEL, 'feedback:applied'], user={'type': 'User'}),
        ]
        self.api.answers = {12: False, 13: True}
        result, body = self.refresh()
        self.assertEqual(result, 'updated')
        self.assertEqual(self.api.writes, [(f'repos/{REPO}/issues/99', 'PATCH', {'body': body})])
        self.assertIn('`#7` | 봇 · 초안 | `7777777` | 실패', body)
        self.assertIn('`#3` | 사람 | `3333333` | 검사 기록 없음', body)
        self.assertIn('`#5` | 사람 | `5555555` | 대기', body)
        self.assertIn(f'`https://github.com/{REPO}/pull/7/checks`', body)
        self.assertIn('| `feedback:needs-review` | 5 |', body)
        self.assertIn('| `feedback:applied` | 1 |', body)
        self.assertIn('| `feedback:source-deleted` | 0 |', body)
        self.assertIn('### 미답 공개판 Q&A · 1개', body)
        self.assertIn('`#12` · `https://github.com/Maokami/vliw-compiler-book-public/discussions/12`', body)
        self.assertNotIn('/discussions/13', body)
        self.assertNotIn(READER_TEXT, body)
        self.assertEqual(body.count('| 2026-12-03 11:00 UTC |'), 6)
        self.assertIn(f'`{HEAD}`', body)
        self.assertIn('원고와 게시본 일치', body)
        self.assertIn('운영자 판단 대기 의견 미러 · 1개', body)

    def test_identical_second_run_has_zero_writes(self):
        self.refresh()
        self.api.writes.clear()
        self.assertEqual(self.refresh()[0], 'unchanged')
        self.assertEqual(self.api.writes, [])

    def test_failed_lookup_never_writes_including_first_run(self):
        self.api.issues = [mirror(12)]
        self.api.answers[12] = False
        self.api.labels = []
        for endpoint in ('release', 'discussion:12', f'repos/{REPO}/pulls?state=open',
                         f'repos/{REPO}/labels',
                         f'repos/{REPO}/actions/workflows/reconcile-pages.yml/runs?branch=main&status=success&per_page=1'):
            with self.subTest(endpoint=endpoint):
                self.api.fail = endpoint
                with self.assertRaisesRegex(RuntimeError, 'lookup failed'):
                    self.refresh()
                self.assertEqual(self.api.writes, [])

    def test_creates_once_and_dry_run_never_bootstraps(self):
        self.api.issues.clear()
        self.api.labels.clear()
        self.assertEqual(self.refresh(dry_run=True)[0], 'dry-run')
        self.assertEqual(self.api.writes, [])
        result, body = self.refresh()
        self.assertEqual(result, 'created')
        self.assertEqual(self.api.writes[0][:2], (f'repos/{REPO}/labels', 'POST'))
        self.assertEqual(self.api.writes[0][2]['name'], board.LABEL)
        self.assertEqual(self.api.writes[1], (f'repos/{REPO}/issues', 'POST',
                         {'title': board.TITLE, 'labels': [board.LABEL], 'body': body}))
        self.api.writes.clear()
        self.assertEqual(self.refresh()[0], 'unchanged')
        self.assertEqual(self.api.writes, [])

    def test_missing_board_with_existing_label_creates_only_issue(self):
        self.api.issues.clear()
        self.assertEqual(self.refresh()[0], 'created')
        self.assertEqual([(p, m) for p, m, _ in self.api.writes], [(f'repos/{REPO}/issues', 'POST')])

    def test_duplicate_and_identity_drift_fail_without_writes(self):
        for conflicting in [issue(98, board.TITLE, [board.LABEL], body='duplicate'), issue(98, board.TITLE, []),
                            issue(98, 'renamed', [board.LABEL])]:
            with self.subTest(conflicting=conflicting):
                self.api.issues = [conflicting, issue(99, board.TITLE, [board.LABEL])]
                with self.assertRaisesRegex(ValueError, '상태판'):
                    self.refresh()
                self.assertEqual(self.api.writes, [])

    def test_title_without_label_cannot_claim_dashboard(self):
        self.api.issues = [issue(99, board.TITLE, [], body='existing')]
        with self.assertRaisesRegex(ValueError, '상태판'):
            self.refresh()
        self.assertEqual(self.api.writes, [])
        self.assertEqual(self.api.issues[0]['body'], 'existing')

    def test_unavailable_or_malformed_data_does_not_replace_existing_body(self):
        self.api.issues += [mirror(12)]
        self.api.answers[12] = False
        discussion = self.api.discussion(12)
        for changed in ({'number': 13}, {'state': 'unrecognized'}, {'answer_chosen_at': 'bad'}):
            with (self.subTest(changed=changed), self.assertRaises(ValueError),
                  patch.object(self.api, 'discussion', return_value=discussion | changed)):
                self.refresh()
        self.assertEqual(self.api.writes, [])
        self.assertEqual(self.api.issues[0]['body'], 'old')

    def test_public_status_still_determines_if_mirrored_question_is_open_and_q_and_a(self):
        self.api.issues += [mirror(12)]
        self.api.answers[12] = False
        discussion = self.api.discussion(12)
        for changed in ({'state': 'closed'}, {'category': {'slug': 'general'}}):
            with self.subTest(changed=changed), patch.object(self.api, 'discussion', return_value=discussion | changed):
                self.assertIn('미답 공개판 Q&A · 0개', self.refresh(dry_run=True)[1])

    def test_invalid_main_sha_or_workflow_response_stops_write(self):
        with (patch.object(self.api, 'get', return_value={'workflow_runs': [run(), run()]}),
              self.assertRaisesRegex(ValueError, '워크플로')):
            self.refresh()
        with (patch.object(board, 'WORKFLOWS', ()), patch.object(self.api, 'get', return_value={'sha': 'invalid'}),
              self.assertRaisesRegex(ValueError, 'SHA')):
            self.refresh()
        self.api.issues[0]['number'] = 0
        with self.assertRaisesRegex(ValueError, '번호'):
            self.refresh()
        self.assertEqual(self.api.writes, [])

    def test_pull_request_rows_in_issue_listing_do_not_claim_dashboard_identity(self):
        self.api.issues.append(issue(98, board.TITLE, [board.LABEL], pull_request={}))
        self.assertEqual(self.refresh()[0], 'updated')

    def test_no_automation_run_renders_no_success_and_no_latest_run(self):
        path = f'repos/{REPO}/actions/workflows/reconcile-pages.yml/runs?branch=main'
        self.api.runs[path + '&per_page=1'] = []
        self.api.runs[path + '&status=success&per_page=1'] = []
        body = self.refresh(dry_run=True)[1]
        self.assertIn('Pages 게시 보정 | 없음 | 실행 기록 없음', body)
        self.assertIn('Pages 게시 보정 · 성공 기록 없음', body)

    def test_warning_thresholds_no_success_and_failed_recent_run(self):
        path = f'repos/{REPO}/actions/workflows/'
        runs = '/runs?branch=main'
        success = '&status=success&per_page=1'
        self.api.runs[path + 'feedback-sync.yml' + runs + success] = []
        self.api.runs[path + 'artifact-import.yml' + runs + success] = [run(updated='2026-12-01T11:59:59Z')]
        self.api.runs[path + 'continuous-ai.yml' + runs + success] = [run(updated='2026-12-01T12:00:00Z')]
        self.api.runs[path + 'reconcile-pages.yml' + runs + '&per_page=1'] = [run('failure', number=31)]
        weekly = path + 'continuous-ai.yml' + runs + '&event=schedule'
        self.api.runs[weekly + success] = [run(updated='2026-11-25T12:00:00Z')]
        self.api.release = OLD
        preview = self.refresh(dry_run=True)[1]
        warnings = preview.split('### 멈춘 것·결정할 것\n\n')[1]
        self.assertIn('독자 의견 동기화 · 성공 기록 없음', warnings)
        self.assertIn('Artifact 가져오기 · 48시간 넘게 성공 없음', warnings)
        self.assertIn(f'Pages 게시 보정 · 최근 실행 실패 · `https://github.com/{REPO}/actions/runs/31`', warnings)
        self.assertNotIn('Continuous AI ·', warnings)
        self.assertNotIn('주간 연구 ·', warnings)
        self.assertNotIn('1시간 넘게', warnings)
        self.api.runs[weekly + success] = [run(updated='2026-11-25T11:59:59Z')]
        self.api.commit_date = '2026-12-03T10:59:59Z'
        preview = self.refresh(dry_run=True)[1]
        self.assertIn('주간 연구 · 8일 넘게 성공 없음', preview)
        self.assertIn('Pages 게시본이 main보다 1시간 넘게 뒤처짐', preview)

    def test_idle_publication_warns_only_if_release_is_behind(self):
        idle = '2026-11-30T12:00:00Z'
        self.api.commit_date = idle
        path = f'repos/{REPO}/actions/workflows/publish-pages.yml/runs?branch=main'
        self.api.runs[path + '&per_page=1'] = [run(updated=idle)]
        self.api.runs[path + '&status=success&per_page=1'] = [run(updated=idle)]
        body = self.refresh(dry_run=True)[1]
        self.assertIn('Pages 게시 | 2026-11-30 12:00 UTC | 성공', body)
        self.assertEqual(body.split('### 멈춘 것·결정할 것\n\n')[1], '- 현재 경고 없음\n')

        self.api.release = OLD
        body = self.refresh(dry_run=True)[1]
        self.assertIn('- 원고와 게시본 불일치\n', body)
        self.assertEqual(body.split('### 멈춘 것·결정할 것\n\n')[1],
                         '- Pages 게시본이 main보다 1시간 넘게 뒤처짐\n')

    def test_publication_failure_warns_even_without_success_history(self):
        path = f'repos/{REPO}/actions/workflows/publish-pages.yml/runs?branch=main'
        self.api.runs[path + '&per_page=1'] = [run('failure', number=33)]
        self.api.runs[path + '&status=success&per_page=1'] = []
        body = self.refresh(dry_run=True)[1]
        self.assertIn('Pages 게시 | 없음 | 실패', body)
        self.assertNotIn('Pages 게시 · 성공 기록 없음', body)
        self.assertIn('Pages 게시 · 최근 실행 실패', body)

    def test_cli_exits_nonzero_on_failed_dry_run(self):
        with patch.object(board, 'GitHub', return_value=self.api), patch('builtins.print') as output:
            self.assertEqual(board.main(['--dry-run']), 0)
            self.assertIn('교재 운영 현황', output.call_args.args[0])
            self.api.fail = 'release'
            self.assertEqual(board.main(['--dry-run']), 1)
            self.assertIn('lookup failed', output.call_args.args[0])
        self.assertEqual(self.api.writes, [])


class GitHubAdapterTest(unittest.TestCase):
    @patch.object(board, 'read_release', return_value=HEAD)
    @patch.object(board.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', ''))
    def test_read_adapters_use_plain_get_and_shared_release_reader(self, command, release):
        api = board.GitHub(dry_run=True)
        path = f'repos/{REPO}/commits/main'
        self.assertEqual(api.get(path), {})
        self.assertEqual(command.call_args.args[0], ['gh', 'api', path])
        self.assertEqual(api.read_release(), HEAD)
        release.assert_called_once_with()

    @patch.object(board.subprocess, 'run')
    def test_pages_are_flattened_and_pagination_failure_is_fatal(self, command):
        path = f'repos/{REPO}/issues?state=all'
        api = board.GitHub(dry_run=True)
        command.return_value = subprocess.CompletedProcess([], 0, '[[{"number":1}],[{"number":2}]]', '')
        self.assertEqual(api.pages(path), [{'number': 1}, {'number': 2}])
        self.assertEqual(
            command.call_args.args[0],
            ['gh', 'api', path + '&per_page=100', '--paginate', '--slurp'],
        )
        command.return_value = subprocess.CompletedProcess([], 0, '[[]]', '')
        self.assertEqual(api.pages(f'repos/{REPO}/labels'), [])
        command.return_value = subprocess.CompletedProcess([], 1, '[[{"number":1}]]', 'HTTP 503')
        with self.assertRaisesRegex(RuntimeError, 'HTTP 503'):
            api.pages(path)
        for invalid in ('{}', '[]', '[[],{}]'):
            command.return_value = subprocess.CompletedProcess([], 0, invalid, '')
            with self.assertRaisesRegex(ValueError, '페이지'):
                api.pages(path)

    @patch.object(board.subprocess, 'run')
    def test_write_adapter_rejects_dry_run_and_suppresses_failed_write_body(self, command):
        path = f'repos/{REPO}/issues/99'
        data = {'body': 'updated'}
        with self.assertRaisesRegex(RuntimeError, 'dry-run'):
            board.GitHub(dry_run=True).write(path, 'PATCH', data)
        command.assert_not_called()
        api = board.GitHub(dry_run=False)
        command.return_value = subprocess.CompletedProcess([], 0, '{}', '')
        api.write(path, 'PATCH', data)
        self.assertEqual(command.call_args.args[0], ['gh', 'api', path, '--method', 'PATCH', '--input', '-'])
        self.assertEqual(json.loads(command.call_args.kwargs['input']), data)
        command.return_value = subprocess.CompletedProcess([], 1, '', READER_TEXT)
        with self.assertRaisesRegex(RuntimeError, '요청 실패') as failure:
            api.write(path, 'PATCH', data)
        self.assertNotIn(READER_TEXT, str(failure.exception))

    @patch.object(board.sync, 'build_opener')
    def test_public_discussion_uses_fixed_endpoint_without_credentials(self, opener):
        response = {'number': 12, 'answer_chosen_at': None}
        open_request = opener.return_value.open
        open_request.return_value.__enter__.return_value.read.return_value = json.dumps(response).encode()
        self.assertEqual(board.GitHub(dry_run=True).discussion(12), response)
        request = open_request.call_args.args[0]
        self.assertEqual(request.full_url, 'https://api.github.com/repos/Maokami/vliw-compiler-book-public/discussions/12')
        self.assertFalse(request.has_header('Authorization'))


if __name__ == '__main__':
    unittest.main()
