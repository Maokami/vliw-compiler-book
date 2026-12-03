"""Synthetic keys and fake gh calls only."""
import contextlib
import getpass
import importlib.util
import io
import json
import os
import subprocess
import sys
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    'setup_claude_actions', Path(__file__).resolve().parents[1] / 'tools/setup_claude_actions.py',
)
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)
KEY = 'synthetic-api-key'
LIST = ['gh', 'secret', 'list', '--repo', 'Maokami/vliw-compiler-book', '--json', 'name']
SET = ['gh', 'secret', 'set', 'ANTHROPIC_API_KEY', '--repo', 'Maokami/vliw-compiler-book']


def result(entries=(), status=0):
    return subprocess.CompletedProcess([], status, json.dumps(entries).encode(), KEY.encode())


class SetupTests(unittest.TestCase):
    def run_main(self, args=(), *, tty=True):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['setup_claude_actions.py', *args]), \
                patch.object(sys.stdin, 'isatty', return_value=tty), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = helper.main()
        self.assertNotIn(KEY, output.getvalue())
        return status, output.getvalue()

    def test_registration_uses_stdin_only_and_checks_new_secret_name(self):
        existing = result([{'name': 'CLAUDE_CODE_OAUTH_TOKEN'}])
        registered = result([{'name': 'ANTHROPIC_API_KEY'}])
        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': KEY, 'CLAUDE_CODE_OAUTH_TOKEN': KEY}), \
                patch('builtins.open', side_effect=AssertionError('registration opened a file')), \
                patch.object(subprocess, 'run', side_effect=[existing, result(), registered]) as run, \
                patch.object(getpass, 'getpass', return_value=KEY) as prompt:
            status, output = self.run_main()
        self.assertEqual(status, 0)
        self.assertIn('등록을 이름 목록으로 확인', output)
        self.assertEqual([call.args[0] for call in run.call_args_list], [LIST, SET, LIST])
        self.assertEqual([call.kwargs['input'] for call in run.call_args_list],
                         [b'', KEY.encode(), b''])
        self.assertTrue(all(call.kwargs['capture_output'] for call in run.call_args_list))
        for call in run.call_args_list:
            self.assertNotIn('ANTHROPIC_API_KEY', call.kwargs['env'])
            self.assertNotIn('CLAUDE_CODE_OAUTH_TOKEN', call.kwargs['env'])
        prompt.assert_called_once()

    def test_existing_api_key_skips_prompt_and_write(self):
        with patch.object(subprocess, 'run', return_value=result([{'name': 'ANTHROPIC_API_KEY'}])) as run, \
                patch.object(getpass, 'getpass') as prompt:
            self.assertEqual(self.run_main()[0], 0)
        prompt.assert_not_called()
        self.assertEqual([call.args[0] for call in run.call_args_list], [LIST])

    def test_help_unknown_args_and_non_tty_do_not_start_registration(self):
        with patch.object(subprocess, 'run') as run:
            for args, tty, expected in [(['--help'], False, 0), (['-h'], True, 0),
                                        ([KEY], True, 2), ([], False, 1)]:
                with self.subTest(args=len(args), tty=tty):
                    self.assertEqual(self.run_main(args, tty=tty)[0], expected)
        run.assert_not_called()

    def test_missing_input_echo_fallback_and_cancellation_do_not_write(self):
        def echo_fallback(*args, **kwargs):
            warnings.warn('echo fallback', getpass.GetPassWarning)
            return KEY

        for value, error in [('', None), ('two words', None), (None, EOFError()),
                             (None, KeyboardInterrupt()), (None, echo_fallback)]:
            with self.subTest(error=error), patch.object(subprocess, 'run', return_value=result()) as run, \
                    patch.object(getpass, 'getpass', return_value=value, side_effect=error):
                self.assertEqual(self.run_main()[0], 1)
                self.assertEqual([call.args[0] for call in run.call_args_list], [LIST])

    def test_invalid_list_does_not_prompt_or_write(self):
        for output in [b'invalid json', b'{}', b'[{"name": 1}]', b'["unexpected"]']:
            malformed = subprocess.CompletedProcess([], 0, output, b'')
            with self.subTest(output=output), patch.object(subprocess, 'run', return_value=malformed) as run, \
                    patch.object(getpass, 'getpass') as prompt:
                self.assertEqual(self.run_main()[0], 1)
                self.assertEqual([call.args[0] for call in run.call_args_list], [LIST])
                prompt.assert_not_called()

    def test_gh_failures_do_not_display_child_output(self):
        for failure in [OSError(KEY), subprocess.TimeoutExpired([KEY], 60),
                        subprocess.CompletedProcess([], 1, KEY.encode(), KEY.encode())]:
            response = [result(), failure]
            with self.subTest(failure=type(failure)), patch.object(subprocess, 'run', side_effect=response) as run, \
                    patch.object(getpass, 'getpass', return_value=KEY):
                self.assertEqual(self.run_main()[0], 1)
                self.assertEqual([call.args[0] for call in run.call_args_list], [LIST, SET])

    def test_missing_confirmation_is_a_failure(self):
        with patch.object(subprocess, 'run', return_value=result()) as run, \
                patch.object(getpass, 'getpass', return_value=KEY):
            status, output = self.run_main()
        self.assertEqual(status, 1)
        self.assertIn('등록 확인에 실패', output)
        self.assertEqual([call.args[0] for call in run.call_args_list], [LIST, SET, LIST])


if __name__ == '__main__':
    unittest.main()
