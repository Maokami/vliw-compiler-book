"""Recovery policy and the publication workflow's dispatch gate."""

import io
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from tools import pages_reconcile as reconcile

ROOT = Path(__file__).resolve().parents[1]
REPO = 'Maokami/vliw-compiler-book'
HEAD = 'a' * 40
OLDER = 'b' * 40
COMMIT_DATE = '2026-12-03T00:00:00Z'
CHECK_RUN = {
    'head_sha': HEAD, 'head_branch': 'main', 'event': 'push',
    'status': 'completed', 'conclusion': 'success',
}


class FakeGitHub:
    def __init__(self, check_runs=None, active=None, failing_path=None):
        self.check_runs = [CHECK_RUN] if check_runs is None else check_runs
        self.active = active
        self.failing_path = failing_path
        self.dispatches = []

    def __call__(self, path, *, dispatch=False):
        if self.failing_path and self.failing_path in path:
            raise RuntimeError('GitHub unavailable')
        if path == f'repos/{REPO}/commits/main':
            return {'sha': HEAD, 'commit': {'committer': {'date': COMMIT_DATE}}}
        checks = f'repos/{REPO}/actions/workflows/check.yml/runs'
        if path == f'{checks}?branch=main&event=push&head_sha={HEAD}&per_page=1':
            return {'workflow_runs': self.check_runs}
        publish = f'repos/{REPO}/actions/workflows/publish-pages.yml'
        if path.startswith(f'{publish}/runs?status=') and path.endswith('&per_page=1'):
            status = path.split('status=')[1].split('&')[0]
            return {'workflow_runs': [{'id': 1}] if status == self.active else []}
        if path == f'{publish}/dispatches' and dispatch:
            self.dispatches.append('main')
            return None
        raise AssertionError(f'Unexpected GitHub API request: {path}')


class ReconcileTests(unittest.TestCase):
    def invoke(self, api, *, release=OLDER, seconds=600, args=()):
        output = io.StringIO()
        now = reconcile.datetime.fromisoformat(COMMIT_DATE.replace('Z', '+00:00')) + timedelta(seconds=seconds)
        with patch.object(reconcile, 'github_api', api), patch.object(
            reconcile, 'read_release', side_effect=release if isinstance(release, Exception) else None,
            return_value=release,
        ), patch.object(reconcile, 'datetime', wraps=reconcile.datetime) as clock, redirect_stdout(output):
            clock.now.return_value = now
            code = reconcile.main(['--repo', REPO, *args])
        self.assertEqual(len(output.getvalue().splitlines()), 1)
        return code, json.loads(output.getvalue())

    def test_dispatch_iff_all_required_conditions_hold(self):
        checks = {
            'success': CHECK_RUN,
            'failure': dict(CHECK_RUN, conclusion='failure'),
            'in_progress': dict(CHECK_RUN, status='in_progress', conclusion=None),
            'missing': None,
        }
        for published, check, age, active, dry_run in itertools.product(
            [HEAD, OLDER], checks, [599, 600, 601], [None, 'in_progress'], [False, True],
        ):
            with self.subTest(published=published, check=check, age=age, active=active, dry_run=dry_run):
                api = FakeGitHub([checks[check]] if checks[check] else [], active)
                code, decision = self.invoke(api, release=published, seconds=age, args=['--dry-run'] if dry_run else [])
                eligible = published == OLDER and check == 'success' and age >= 600 and active is None
                expected = 'plan' if eligible and dry_run else 'dispatch' if eligible else 'skip'
                self.assertEqual(code, 0)
                self.assertEqual(decision['decision'], expected)
                self.assertTrue(decision['reason'])
                self.assertEqual(api.dispatches, ['main'] if eligible and not dry_run else [])

    def test_every_active_publish_status_blocks_dispatch(self):
        for status in ('requested', 'queued', 'pending', 'waiting', 'in_progress'):
            with self.subTest(status=status):
                api = FakeGitHub(active=status)
                self.assertEqual(self.invoke(api)[1]['reason'], 'publication_active')
                self.assertEqual(api.dispatches, [])

    def test_unreadable_release_reports_why(self):
        release_url = 'https://maokami.github.io/vliw-compiler-book-public/release.json'
        for response, error in (
            (HTTPError(release_url, 404, 'Not Found', {}, None), '404'),
            (IncompleteRead(b'partial response'), 'IncompleteRead'),
            (io.BytesIO(b'not json'), 'Expecting value'),
            (io.BytesIO(b'{"source_commit":"bad"}'), 'source_commit'),
            (io.BytesIO(b'[]'), 'source_commit'),
        ):
            with self.subTest(error=error), patch.object(reconcile, 'urlopen') as fetch:
                api = FakeGitHub()
                if isinstance(response, Exception):
                    fetch.side_effect = response
                else:
                    fetch.return_value = response
                with patch.object(reconcile, 'github_api', api), redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(reconcile.main(['--repo', REPO]), 0)
                fetch.assert_called_once_with(release_url, timeout=10)
                decision = json.loads(output.getvalue())
                self.assertEqual(decision['reason'], 'release_unavailable')
                self.assertIn(error, decision['detail'])
                self.assertEqual(api.dispatches, [])

    def test_valid_release_is_read_as_the_published_revision(self):
        payload = io.BytesIO(json.dumps({'source_commit': HEAD}).encode())
        with patch.object(reconcile, 'urlopen', return_value=payload):
            code, decision = self.invoke(FakeGitHub(), release=reconcile.read_release())
        self.assertEqual(code, 0)
        self.assertEqual(decision['published_sha'], HEAD)
        self.assertEqual(decision['reason'], 'already_published')

    def test_check_gate_rejects_a_successful_run_for_a_different_revision(self):
        runs = {'workflow_runs': [dict(CHECK_RUN, head_sha=OLDER)]}
        with patch.object(
            reconcile.subprocess, 'run', return_value=Mock(returncode=0, stdout=json.dumps(runs)),
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(reconcile.main(['--repo', REPO, '--check-sha', HEAD]), 0)
        self.assertEqual(output.getvalue(), 'mismatch\n')

    def test_github_api_failure_fails_closed(self):
        for failing_path in ('/commits/main', 'check.yml/runs', 'publish-pages.yml/runs', '/dispatches'):
            with self.subTest(path=failing_path):
                api = FakeGitHub(failing_path=failing_path)
                code, output = self.invoke(api)
                self.assertEqual(code, 1)
                self.assertEqual(output, {
                    'decision': 'error', 'reason': 'github_api_error', 'detail': 'GitHub unavailable',
                })
                self.assertEqual(api.dispatches, [])

    def test_github_api_dispatch_posts_only_main(self):
        path = f'repos/{REPO}/actions/workflows/publish-pages.yml/dispatches'
        with patch.object(reconcile.subprocess, 'run', return_value=Mock(returncode=0, stdout='')) as command:
            reconcile.github_api(path, dispatch=True)
        command.assert_called_once_with(
            ['gh', 'api', path, '--method', 'POST', '--raw-field', 'ref=main'],
            check=False, capture_output=True, text=True, timeout=30,
        )

    def test_github_cli_failure_is_reported(self):
        with patch.object(
            reconcile.subprocess, 'run', return_value=Mock(returncode=1, stderr='gh: denied\n'),
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(reconcile.main(['--repo', REPO, '--check-sha', HEAD]), 1)
        self.assertEqual(json.loads(output.getvalue())['detail'], 'gh: denied')

    def test_repository_is_required_without_runner_context(self):
        with (
            patch.dict(os.environ, clear=True),
            patch('sys.stderr', new_callable=io.StringIO) as errors,
            self.assertRaises(SystemExit) as stopped,
        ):
            reconcile.main(['--dry-run'])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn('GITHUB_REPOSITORY', errors.getvalue())


class PublishWorkflowTests(unittest.TestCase):
    def test_dispatch_enters_the_common_publish_job(self):
        workflow = (ROOT / '.github/workflows/publish-pages.yml').read_text()
        self.assertRegex(workflow, r'(?m)^  workflow_dispatch:$')
        self.assertIn("github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", workflow)
        self.assertIn("github.event.workflow_run.head_sha || 'refs/heads/main'", workflow)
        self.assertEqual(workflow.count("if: steps.source.outputs.sha != ''"), 3)

    def test_source_step_accepts_only_current_successful_main_push(self):
        workflow = (ROOT / '.github/workflows/publish-pages.yml').read_text()
        match = re.search(
            r'(?m)^        id: source\n.*?^        run: \|\n((?:^          [^\n]*\n)+)',
            workflow, re.DOTALL,
        )
        assert match is not None
        command = '\n'.join(line[10:] for line in match[1].splitlines())
        self.assertIn('tools/pages_reconcile.py', command)
        for event, main, run, accepted in (
            ('workflow_dispatch', HEAD, CHECK_RUN, True),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, conclusion='failure'), False),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, conclusion=None), False),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, status='in_progress', conclusion=None), False),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, head_sha=OLDER), False),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, event='pull_request'), False),
            ('workflow_dispatch', HEAD, dict(CHECK_RUN, head_branch='feature'), False),
            ('workflow_dispatch', HEAD, None, False),
            ('workflow_dispatch', OLDER, CHECK_RUN, False),
            ('workflow_run', HEAD, None, True),
            ('workflow_run', OLDER, None, False),
        ):
            with self.subTest(event=event, main=main, run=run), tempfile.TemporaryDirectory() as directory:
                path = Path(directory)
                output = path / 'github-output'
                scripts = {
                    'git': f'import sys\nassert sys.argv[1:] == ["rev-parse", "HEAD"]\nprint("{HEAD}")\n',
                    'gh': f'import sys\n{self.fake_gh(main, run)}',
                }
                for name, script in scripts.items():
                    executable = path / name
                    executable.write_text(f'#!{sys.executable}\n{script}')
                    executable.chmod(0o755)
                env = dict(os.environ, PATH=f'{path}:{os.environ["PATH"]}', GITHUB_OUTPUT=str(output),
                           GITHUB_EVENT_NAME=event, GITHUB_REPOSITORY=REPO)
                subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', command], cwd=ROOT, env=env, check=True,
                               capture_output=True, text=True)
                self.assertEqual(output.read_text() if output.exists() else '', f'sha={HEAD}\n' if accepted else '')

    @staticmethod
    def fake_gh(main, run):
        checks = f'repos/{REPO}/actions/workflows/check.yml/runs?branch=main&event=push&head_sha={HEAD}&per_page=1'
        return (
            f'if sys.argv[1:] == ["api", "repos/{REPO}/git/ref/heads/main", "--jq", ".object.sha"]:\n'
            f'    print("{main}")\n'
            f'else:\n'
            f'    assert sys.argv[1:] == ["api", {checks!r}], sys.argv\n'
            f'    print({json.dumps({"workflow_runs": [run] if run else []})!r})\n'
        )
