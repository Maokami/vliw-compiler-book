"""Exercise the diagnostic step's Python entry point with synthetic SDK logs."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'tools/claude_failure_diagnostics.py'


class ClaudeFailureDiagnostics(unittest.TestCase):
    def run_step(self, execution_json, *, use_summary=True):
        with tempfile.TemporaryDirectory() as directory:
            execution_file = Path(directory) / 'execution.json'
            summary = Path(directory) / 'summary'
            env = {'CLAUDE_EXECUTION_FILE': str(execution_file)}
            if use_summary:
                env['GITHUB_STEP_SUMMARY'] = str(summary)
            if execution_json is not None:
                execution_file.write_text(execution_json, encoding='utf-8')
            run = subprocess.run([sys.executable, str(SCRIPT)], env=env,
                                 check=True, capture_output=True, text=True)
            self.assertEqual(run.stderr, '')
            return run.stdout, summary.read_text(encoding='utf-8') if summary.exists() else ''

    def test_only_last_result_reaches_annotation_and_summary(self):
        output, summary = self.run_step(json.dumps([
            {'type': 'user', 'message': 'PRIVATE_PROMPT'},
            {'type': 'assistant', 'message': 'MODEL_OUTPUT', 'result': 'ASSISTANT_RESULT'},
            {'type': 'result', 'is_error': True, 'result': 'EARLIER_RESULT'},
            {'type': 'result', 'is_error': True, 'subtype': 'success',
             'api_error_status': 401, 'result': 'Invalid API key · Fix external API key',
             'errors': ['PRIVATE_ERRORS'], 'headers': {'X-Test': 'PRIVATE_HEADER'},
             'env': {'OTHER_CREDENTIAL': 'PRIVATE_ENV'}, 'structured_output': 'PRIVATE_BODY'},
            None,
        ]))
        expected = ('Claude proposal failed | is_error=true | subtype=success | api_error_status=401'
                    ' | result=Invalid API key · Fix external API key')
        self.assertEqual(output, f'::error::{expected}\n')
        self.assertEqual(summary, f'### Claude proposal failure\n\n<pre>{expected}</pre>\n')

    def test_successful_result_text_and_untyped_metadata_are_omitted(self):
        for invalid_status in (True, None, 99, 600):
            with self.subTest(api_error_status=invalid_status):
                output, summary = self.run_step(json.dumps([
                    {'type': 'result', 'is_error': False, 'subtype': 'success',
                     'api_error_status': invalid_status, 'result': 'MODEL_OUTPUT'},
                ]))
                self.assertEqual(output,
                                 '::error::Claude proposal failed | is_error=false | subtype=success\n')
                self.assertNotIn('MODEL_OUTPUT', summary)

    def test_masks_keys_before_truncating_and_escapes_both_outputs(self):
        result = 'API error <tag> %0A \x1b' + 'x' * 260 + ' SK-ANT-' + 'z' * 100 + '\n::warning::SECOND_LINE'
        output, summary = self.run_step(json.dumps([
            {'type': 'result', 'subtype': 'error_during_execution', 'is_error': True,
             'result': result},
        ]))
        log_text = output.split(' | result=')[1].strip()
        self.assertLessEqual(len(log_text.replace('%25', '%')), 300)
        self.assertIn('<tag> %250A', log_text)
        self.assertIn('&lt;tag&gt; %0A', summary)
        for rendered in (output, summary):
            self.assertIn('[REDACTED]', rendered)
            for withheld in ('SK-ANT-', 'zzzz', 'SECOND_LINE', '\x1b'):
                self.assertNotIn(withheld, rendered)

        output, _ = self.run_step(json.dumps([
            {'type': 'result', 'is_error': True, 'result': 'Failure: ' + 'x' * 500},
        ]))
        self.assertEqual(len(output.split(' | result=')[1].strip()), 300)

    def test_suppresses_header_and_environment_dumps_in_error_text(self):
        for message in ('API error: Authorization: Bearer PRIVATE',
                        'API error: X-Custom: PRIVATE',
                        'API error: {"headers": {"custom": "PRIVATE"}}',
                        'API error: HOOK_SECRET=PRIVATE'):
            with self.subTest(message=message):
                output, summary = self.run_step(json.dumps([
                    {'type': 'result', 'is_error': True, 'result': message},
                ]))
                for rendered in (output, summary):
                    self.assertIn('is_error=true', rendered)
                    self.assertNotIn('PRIVATE', rendered)

    def test_missing_or_malformed_log_emits_only_fixed_diagnostic(self):
        for execution_json in (None, '{"type":"result"}', 'PRIVATE_MALFORMED',
                               '[{"type":"assistant","message":"PRIVATE"}]',
                               '[' * 1200 + ']' * 1200):
            with self.subTest(execution_json=str(execution_json)[:30]):
                output, summary = self.run_step(execution_json)
                self.assertEqual(output,
                                 '::error::Claude proposal failed | no readable SDK result\n')
                self.assertNotIn('PRIVATE', summary)

    def test_invalid_field_values_and_unset_summary(self):
        output, summary = self.run_step(json.dumps([
            {'type': 'result', 'is_error': 'true', 'result': 'PRIVATE',
             'subtype': 'PRIVATE'},
        ]), use_summary=False)
        self.assertEqual(output, '::error::Claude proposal failed\n')
        self.assertEqual(summary, '')

    def test_null_or_non_string_error_and_subtype(self):
        for value in (None, {'text': 'PRIVATE'}, ''):
            with self.subTest(value=value):
                output, summary = self.run_step(json.dumps([
                    {'type': 'result', 'is_error': True, 'result': value, 'subtype': value},
                ]))
                self.assertEqual(output, '::error::Claude proposal failed | is_error=true\n')
                self.assertNotIn('PRIVATE', summary)
