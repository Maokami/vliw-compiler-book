"""Run the Pages publication step with controlled GitHub API responses."""

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://api.github.com/meta'
TOKEN = 'fake-actions-token'
DEPLOY_KEY = 'fake-deploy-key'
KEYS = ['ssh-ed25519 QUJD', 'ssh-rsa REVG']
VALID_BODY = json.dumps({'ssh_keys': KEYS})
OK = ('200', 0, '999', VALID_BODY)
FORBIDDEN = ('403', 0, '0', f'error mentioning {TOKEN} and {DEPLOY_KEY}')


class PagesHostKeyTests(unittest.TestCase):
    def run_step(self, responses, token=TOKEN):
        workflow = (ROOT / '.github/workflows/publish-pages.yml').read_text()
        step = workflow.split('      - name: Update the public reader repository\n', 1)[1]
        step = step.split('\n      - name:', 1)[0]
        command = '\n'.join(line[10:] for line in step.split('        run: |\n', 1)[1].splitlines())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            scripts = {
                'curl': f'''
import json
import os
import sys
from pathlib import Path

calls = Path(os.environ['CALLS'])
previous = calls.read_text().splitlines()
status, exit_code, remaining, body = {responses!r}[len(previous)]
args = sys.argv[1:]
auth = sys.stdin.read().strip() if '@-' in args else ''
with calls.open('a') as output:
    print(json.dumps((args, auth)), file=output)
if '-fsS' in args and status != '200':
    print(f'curl: (22) The requested URL returned error: {{status}}', file=sys.stderr)
    sys.exit(22)
print(body)
if '--write-out' in args:
    if remaining is not None:
        print(f'X-RateLimit-Remaining: {{remaining}}', file=sys.stderr)
    print('X-Unrelated: {TOKEN}', file=sys.stderr)
    print(f'\\n{{status}}', end='', file=sys.stderr)
sys.exit(exit_code)
''',
                'git': '''
import os
import shlex
import sys
from pathlib import Path

if sys.argv[1] == 'clone':
    ssh = shlex.split(os.environ['GIT_SSH_COMMAND'])
    assert 'StrictHostKeyChecking=yes' in ssh
    assert Path(ssh[ssh.index('-i') + 1]).read_text() == os.environ['PAGES_DEPLOY_KEY'] + '\\n'
    known_hosts = next(arg.split('=', 1)[1] for arg in ssh if arg.startswith('UserKnownHostsFile='))
    Path(os.environ['USED_HOST_KEYS']).write_text(Path(known_hosts).read_text())
    Path(sys.argv[-1]).mkdir()
else:
    assert sys.argv[1:] in (['add', '-A'], ['diff', '--cached', '--quiet']), sys.argv
''',
                'rsync': '',
            }
            for name, script in scripts.items():
                executable = path / name
                executable.write_text(f'#!{sys.executable}\n{script}')
                executable.chmod(0o755)
            calls = path / 'curl-calls'
            calls.touch()
            keys = path / 'used-host-keys'
            token_in_step = 'GITHUB_TOKEN: ${{ github.token }}' in step
            env = dict(os.environ, PATH=f'{path}:{os.environ["PATH"]}', CALLS=str(calls),
                       USED_HOST_KEYS=str(keys), GITHUB_TOKEN=token if token_in_step else '',
                       PAGES_DEPLOY_KEY=DEPLOY_KEY)
            result = subprocess.run(
                ['bash', '-e', '-o', 'pipefail', '-c', command], cwd=ROOT, env=env,
                capture_output=True, text=True, timeout=15, check=False,
            )
            self.assertNotIn(TOKEN, result.stdout + result.stderr)
            self.assertNotIn(DEPLOY_KEY, result.stdout + result.stderr)
            requests = [json.loads(line) for line in calls.read_text().splitlines()]
            return result, requests, keys.read_text() if keys.exists() else None

    def assert_authenticated(self, requests, count):
        self.assertEqual(len(requests), count)
        for args, auth in requests:
            self.assertIn(URL, args)
            self.assertNotIn(TOKEN, shlex.join(args))
            self.assertEqual(auth, f'Authorization: Bearer {TOKEN}')

    def assert_keys_used(self, result, keys):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(keys, ''.join(f'github.com {key}\n' for key in KEYS))

    def test_retries_403_then_publishes(self):
        result, requests, keys = self.run_step([FORBIDDEN, OK])
        self.assert_keys_used(result, keys)
        self.assert_authenticated(requests, 2)
        self.assertIn('HTTP 403', result.stderr)
        self.assertIn('retrying in 1s', result.stderr)

    def test_persistent_403_fails_before_clone_with_diagnostics(self):
        result, requests, keys = self.run_step([FORBIDDEN] * 3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(keys)
        self.assert_authenticated(requests, 3)
        self.assertIn('retrying in 2s', result.stderr)
        self.assertRegex(result.stderr, re.escape(URL) + r'.*authenticated.*HTTP 403.*remaining=0.*3/3.*giving up')

    def test_success_uses_github_keys_without_retry(self):
        result, requests, keys = self.run_step([OK])
        self.assert_keys_used(result, keys)
        self.assert_authenticated(requests, 1)
        self.assertEqual(result.stderr, '')

    def test_retries_server_error_and_network_error(self):
        result, requests, keys = self.run_step([('503', 0, None, ''), ('000', 7, None, ''), OK])
        self.assert_keys_used(result, keys)
        self.assert_authenticated(requests, 3)
        self.assertIn('HTTP 503', result.stderr)
        self.assertIn('HTTP 000', result.stderr)
        self.assertIn('curl exit 7', result.stderr)
        self.assertNotIn('remaining=', result.stderr)

    def test_rate_limited_request_can_recover(self):
        result, requests, keys = self.run_step([('429', 0, None, ''), OK])
        self.assert_keys_used(result, keys)
        self.assert_authenticated(requests, 2)

    def test_curl_error_without_status_stops_after_three_attempts(self):
        result, requests, keys = self.run_step([('', 7, None, '')] * 3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(keys)
        self.assert_authenticated(requests, 3)
        self.assertRegex(result.stderr, r'HTTP 000.*curl exit 7.*3/3.*giving up')

    def test_non_retryable_response_fails_before_clone(self):
        result, requests, keys = self.run_step([('401', 0, TOKEN, '')])
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(keys)
        self.assert_authenticated(requests, 1)
        self.assertIn('HTTP 401', result.stderr)
        self.assertIn('giving up', result.stderr)
        self.assertNotIn('remaining=', result.stderr)

    def test_invalid_key_response_fails_before_clone(self):
        for body in ('not JSON', 'null', '{}', '{"ssh_keys":[]}', '{"ssh_keys":"key"}',
                     '{"ssh_keys":[42]}', json.dumps({'ssh_keys': [KEYS[0], 'ssh-ed25519 x\nother host']})):
            with self.subTest(body=body):
                result, requests, keys = self.run_step([('200', 0, '999', body)])
                self.assertNotEqual(result.returncode, 0)
                self.assertIsNone(keys)
                self.assert_authenticated(requests, 1)
                self.assertIn('HTTP 200', result.stderr)
                self.assertIn('invalid ssh_keys', result.stderr)

    def test_missing_token_fails_without_querying_meta(self):
        result, requests, keys = self.run_step([], token='')
        self.assertNotEqual(result.returncode, 0)
        self.assertIsNone(keys)
        self.assertEqual(requests, [])
        self.assertIn(URL, result.stderr)
        self.assertIn('unauthenticated', result.stderr)
        self.assertIn('GITHUB_TOKEN is missing', result.stderr)
