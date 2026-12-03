"""Synthetic credentials and fake processes only; never invoke real Claude/gh."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('setup_claude_actions', Path(__file__).resolve().parents[1] / 'tools/setup_claude_actions.py')
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
TOKEN = b'sk-ant-oat01-' + b'A1_b-' * 24
AUTH = {'loggedIn': True, 'authMethod': 'claude.ai', 'apiProvider': 'firstParty', 'subscriptionType': 'max'}
URL = 'https://claude.ai/oauth/authorize?client_id=public&response_type=code&state=public-state&code_challenge=public-challenge'


class SetupTests(unittest.TestCase):
    def test_help_and_unknown_args_never_start_auth_or_reflect_input(self):
        for args, expected in [(['--help'], 0), (['-h'], 0), ([TOKEN.decode()], 2)]:
            output = io.StringIO()
            with patch.object(sys, 'argv', ['setup_claude_actions.py', *args]), \
                    patch.object(helper, 'setup') as setup, \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                self.assertEqual(helper.main(), expected)
            setup.assert_not_called()
            self.assertNotIn(TOKEN.decode(), output.getvalue())

    def test_ansi_wrapped_token_is_parsed_after_complete_output(self):
        output = b'Private diagnostic must stay hidden\n\n\x1b[32m' + TOKEN[:60] + b'\x1b[0m\r\n' + TOKEN[60:] + b'\n\nStore this token securely.\n'
        self.assertEqual(helper.extract_token(output), TOKEN)
        for invalid in (TOKEN[:30], TOKEN + b'\n\n' + TOKEN.replace(b'A1', b'B2'), b'No token'):
            with self.assertRaises(helper.SetupError) as caught:
                helper.extract_token(invalid)
            self.assertNotIn(TOKEN.decode(), str(caught.exception))

    def test_ink_frames_are_boundaries_and_partial_redraws_use_only_complete_token(self):
        for output in (b'Created: ' + TOKEN + b'\x1b[2KDone',
                       TOKEN[:85] + b'\x1b[2K' + TOKEN + b'\n'):
            self.assertEqual(helper.extract_token(output), TOKEN)
        with self.assertRaises(helper.SetupError):
            helper.extract_token(TOKEN[:60] + b'\x1b[2K' + TOKEN[60:])
        with self.assertRaises(helper.SetupError):
            helper.extract_token(TOKEN + TOKEN)

    def test_only_public_official_approval_url_is_displayable(self):
        self.assertEqual(helper.approval_urls((URL + '\n').encode()), {URL})
        long_lived = URL + '&expires_in=31536000'
        self.assertEqual(helper.approval_urls((long_lived + '\n').encode()), {long_lived})
        for unsafe in (URL.replace('claude.ai', 'claude.ai.evil.invalid'), URL + '&access_token=private',
                       URL + '&code=secret-code', URL.replace('https:', 'http:'), URL + '#private',
                       URL + '&expires_in=private', URL + '&expires_in=999999999'):
            self.assertEqual(helper.approval_urls((unsafe + '\n').encode()), set())

    def test_prompt_diagnostics_never_relay_query_values_or_unknown_key_text(self):
        output = (URL + '&login_hint=private@example.invalid&private_key_name=secret-value\nPress Enter').encode()
        messages = '\n'.join(helper.safe_prompts(output))
        self.assertIn('Enter', messages)
        self.assertIn('login_hint', messages)
        for private in ('private@example.invalid', 'secret-value', 'private_key_name', 'public-state'):
            self.assertNotIn(private, messages)

    def test_real_pty_fake_child_gets_tty_and_hidden_input(self):
        read_fd, write_fd = os.pipe()
        os.write(write_fd, b'private-browser-code\n')
        os.close(write_fd)
        child = '''import os,sys,time
assert os.isatty(0) and os.isatty(1) and os.isatty(2)
print("hidden diagnostic and private account details", flush=True)
print(%r, flush=True)
code=sys.stdin.readline()
assert code.strip()=="private-browser-code"
token=b"sk-ant-oat01-"+b"A1_b-"*24
os.write(1,b"\\n\\x1b[32m"+token[:60])
time.sleep(.03)
os.write(1,b"\\x1b[0m\\r\\n"+token[60:]+b"\\n\\nStore securely.\\n")
''' % URL
        messages = []
        try:
            token = helper.capture_token({}, time.monotonic() + 5, read_fd, messages.append,
                                         (sys.executable, '-c', child))
        finally:
            os.close(read_fd)
        self.assertEqual(token, TOKEN)
        displayed = '\n'.join(messages)
        self.assertIn(URL, displayed)
        for private in (TOKEN.decode(), TOKEN[:60].decode(), 'private-browser-code', 'hidden diagnostic', 'account details'):
            self.assertNotIn(private, displayed)

    def test_fake_child_failure_and_timeout_do_not_return_token(self):
        for child, timeout in [('import os; os.write(1,b"\\n\\nsk-ant-oat01-"+b"A"*100+b"\\n\\n"); raise SystemExit(2)', 5),
                               ('import time; time.sleep(10)', .1)]:
            read_fd, write_fd = os.pipe()
            os.close(write_fd)
            try:
                with self.assertRaises(helper.SetupError):
                    helper.capture_token({}, time.monotonic() + timeout, read_fd, lambda _: None,
                                         (sys.executable, '-c', child))
            finally:
                os.close(read_fd)

    def test_registration_uses_stdin_only_and_never_reads_credential_files(self):
        calls = []
        def run(args, **kwargs):
            calls.append((args, kwargs))
            self.assertNotIn(TOKEN.decode(), json.dumps(args))
            self.assertNotIn(TOKEN.decode(), json.dumps(kwargs['env']))
            self.assertNotIn('ANTHROPIC_API_KEY', kwargs['env'])
            self.assertNotIn('CLAUDE_CODE_OAUTH_TOKEN', kwargs['env'])
            if args[:3] == ['claude', 'auth', 'status']:
                out = json.dumps(AUTH).encode()
            elif args[:3] == ['gh', 'secret', 'set']:
                self.assertEqual(args, ['gh', 'secret', 'set', helper.SECRET, '--repo', helper.REPO])
                self.assertEqual(kwargs['input'], TOKEN)
                out = b'private output must not be displayed'
            else:
                registered = any(a[:3] == ['gh', 'secret', 'set'] for a, _ in calls)
                out = json.dumps([{'name': helper.SECRET}] if registered else []).encode()
            return subprocess.CompletedProcess(args, 0, out, b'private stderr')
        messages = []
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'must-not-use', 'CLAUDE_CODE_OAUTH_TOKEN': 'must-not-reuse'}), \
                patch.object(helper.subprocess, 'run', side_effect=run), \
                patch.object(helper, 'capture_token', return_value=TOKEN) as capture, \
                patch('builtins.open', side_effect=AssertionError('Credential file access is forbidden')):
            helper.setup(0, messages.append)
        self.assertEqual(len(calls), 4)
        self.assertEqual(capture.call_count, 1)
        self.assertIn('등록을 이름 목록으로 확인', messages[-1])
        self.assertNotIn('private', '\n'.join(messages))

    def test_existing_secret_skips_authentication_and_writes(self):
        messages = []
        with patch.object(helper, 'run_hidden', return_value=json.dumps([{'name': helper.SECRET}]).encode()) as run, \
                patch.object(helper, 'capture_token') as capture:
            helper.setup(0, messages.append)
        self.assertEqual(run.call_count, 1)
        capture.assert_not_called()
        self.assertIn('변경 없이 건너뜁니다', messages[0])

    def test_read_errors_and_wrong_auth_stop_without_capture_or_success(self):
        for auth in (dict(AUTH, loggedIn=False), dict(AUTH, authMethod='api_key'),
                     dict(AUTH, apiProvider='bedrock'), dict(AUTH, subscriptionType=None)):
            with patch.object(helper, 'run_hidden', side_effect=[b'[]', json.dumps(auth).encode()]), \
                    patch.object(helper, 'capture_token') as capture:
                with self.assertRaises(helper.SetupError):
                    helper.setup(0, lambda _: self.fail('Unexpected success'))
                capture.assert_not_called()
        failed = subprocess.CompletedProcess(['gh'], 1, TOKEN, TOKEN)
        with patch.object(helper.subprocess, 'run', return_value=failed):
            with self.assertRaises(helper.SetupError) as caught:
                helper.setup(0, lambda _: self.fail('Unexpected success'))
        self.assertNotIn(TOKEN.decode(), str(caught.exception))

    def test_failed_write_or_missing_confirmation_never_reports_success(self):
        for responses in ([b'[]', json.dumps(AUTH).encode(), helper.SetupError('등록 실패')],
                          [b'[]', json.dumps(AUTH).encode(), b'', b'[]']):
            messages = []
            with patch.object(helper, 'run_hidden', side_effect=responses), \
                    patch.object(helper, 'capture_token', return_value=TOKEN):
                with self.assertRaises(helper.SetupError):
                    helper.setup(0, messages.append)
            self.assertFalse(any('등록을 이름 목록으로 확인' in message for message in messages))


if __name__ == '__main__':
    unittest.main()
