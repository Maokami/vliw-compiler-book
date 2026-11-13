import contextlib
import getpass
import importlib.util
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/setup_github_login.py'
spec = importlib.util.spec_from_file_location('setup_github_login', SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)
ID = 'Ov23liLocalTestOnly'
SECRET = 'local-test-secret-never-a-real-credential'


class SetupGitHubLoginTests(unittest.TestCase):
    def test_replaces_only_oauth_keys_and_preserves_other_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.dev.vars'
            other = '# existing settings\r\nOTHER_TOKEN="keep-this-test-value"\r\nGITHUB_CLIENT_ID_EXTRA=keep\r\n'
            path.write_bytes((other + 'GITHUB_CLIENT_ID=old-id\nexport GITHUB_CLIENT_SECRET = "old-secret"\nGITHUB_CLIENT_ID=duplicate\n').encode())
            path.chmod(0o644)
            setup.save_credentials(path, ID, SECRET)
            content = path.read_bytes().decode()
            self.assertTrue(content.startswith(other))
            self.assertEqual(content.count('GITHUB_CLIENT_ID='), 1)
            self.assertEqual(content.count('GITHUB_CLIENT_SECRET='), 1)
            self.assertNotIn('old-id', content)
            self.assertNotIn('old-secret', content)
            self.assertIn('GITHUB_CLIENT_ID=' + ID + '\n', content)
            self.assertIn('GITHUB_CLIENT_SECRET=' + SECRET + '\n', content)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_new_file_is_private_before_atomic_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.dev.vars'
            replace = os.replace
            def checked_replace(source, target):
                self.assertEqual(target, path)
                self.assertFalse(path.exists())
                self.assertEqual(stat.S_IMODE(Path(source).stat().st_mode), 0o600)
                replace(source, target)
            with patch.object(setup.os, 'replace', side_effect=checked_replace):
                setup.save_credentials(path, ID, SECRET)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_empty_unsafe_and_multiline_values_leave_existing_file_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.dev.vars'
            path.write_text('OTHER=preserved\n')
            for invalid in ['', ' ', 'with space', '"quoted"', "'quoted'", 'line\nNEXT=bad', 'line\rbreak', 'a\x00b', 'token$(command)', 'x' * 513]:
                for values in [(invalid, SECRET), (ID, invalid)]:
                    with self.subTest(invalid=repr(invalid), field=values.index(invalid)):
                        with self.assertRaises(ValueError):
                            setup.save_credentials(path, *values)
                        self.assertEqual(path.read_text(), 'OTHER=preserved\n')

    def test_live_and_broken_symlinks_are_rejected_without_touching_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for exists in [True, False]:
                target = root / ('target-present' if exists else 'target-missing')
                if exists:
                    target.write_text('OTHER=untouched\n')
                path = root / '.dev.vars'
                path.symlink_to(target)
                with self.assertRaises(OSError):
                    setup.save_credentials(path, ID, SECRET)
                self.assertTrue(path.is_symlink())
                self.assertEqual(target.exists(), exists)
                if exists:
                    self.assertEqual(target.read_text(), 'OTHER=untouched\n')
                path.unlink()

    def test_failed_replace_leaves_original_and_removes_private_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.dev.vars'
            path.write_text('OTHER=preserved\n')
            with patch.object(setup.os, 'replace', side_effect=OSError('test write failure')):
                with self.assertRaises(OSError):
                    setup.save_credentials(path, ID, SECRET)
            self.assertEqual(path.read_text(), 'OTHER=preserved\n')
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_changed_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '.dev.vars'
            path.write_text('OTHER=before\n')
            fsync = os.fsync
            def concurrent_change(fd):
                path.write_text('OTHER=changed-by-another-writer\n')
                fsync(fd)
            with patch.object(setup.os, 'fsync', side_effect=concurrent_change):
                with self.assertRaises(ValueError):
                    setup.save_credentials(path, ID, SECRET)
            self.assertEqual(path.read_text(), 'OTHER=changed-by-another-writer\n')
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_interactive_flow_hides_both_inputs_and_prints_only_safe_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stdout, stderr = io.StringIO(), io.StringIO()
            with patch.object(setup, 'ROOT', root), patch.object(setup.sys.stdin, 'isatty', return_value=True), \
                    patch.object(setup.getpass, 'getpass', side_effect=[ID, SECRET]) as hidden, \
                    contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(setup.main([]), 0)
            self.assertEqual(hidden.call_count, 2)
            output = stdout.getvalue() + stderr.getvalue()
            self.assertNotIn(ID, output)
            self.assertNotIn(SECRET, output)
            self.assertIn(setup.REGISTRATION_URL, output)
            for label, value in setup.PUBLIC_FIELDS:
                self.assertIn(label + ': ' + value, output)
            self.assertIn('안전하게 저장했습니다', output)
            self.assertTrue((root / '.dev.vars').exists())

    def test_hidden_input_fallback_and_io_errors_never_echo_values(self):
        with tempfile.TemporaryDirectory() as directory:
            for failure in [getpass.GetPassWarning('echo unavailable'), EOFError(), KeyboardInterrupt(), OSError(SECRET)]:
                with self.subTest(failure=type(failure).__name__):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with patch.object(setup, 'ROOT', Path(directory)), patch.object(setup.sys.stdin, 'isatty', return_value=True), \
                            patch.object(setup.getpass, 'getpass', side_effect=failure), \
                            contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                        self.assertEqual(setup.main([]), 1)
                    self.assertNotIn(SECRET, stdout.getvalue() + stderr.getvalue())
                    self.assertFalse((Path(directory) / '.dev.vars').exists())

    def test_non_tty_rejects_before_prompt_or_file_access_and_help_works(self):
        with patch.object(setup.sys.stdin, 'isatty', return_value=False), \
                patch.object(setup.getpass, 'getpass') as hidden, patch.object(setup, 'save_credentials') as save, \
                contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(setup.main([]), 1)
            self.assertIn('TTY', errors.getvalue())
            hidden.assert_not_called()
            save.assert_not_called()
        result = subprocess.run([sys.executable, str(SCRIPT), '--help'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('.dev.vars', result.stdout)
        result = subprocess.run([sys.executable, str(SCRIPT), '--secret', SECRET], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(SECRET, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
