"""Candidate-check failure reports: fixed status, trusted test names, and the workflow wiring."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('continuous_ai', REPO / 'tools/continuous_ai.py')
ai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ai)
BASE = 'a' * 40
SHA = 'c' * 64
HOSTILE = ['@maintainer', '**bold**', '<img src=x onerror=alert(1)>', '[link](https://attacker.test)', '`code`']


def env(**outcomes):
    values = {'BASE_SHA': BASE, 'PROPOSAL_SHA': SHA, 'HAS_EDITS': 'true'}
    for step, _ in ai.CANDIDATE_CHECKS:
        values['OUTCOME_' + step.upper()] = outcomes.get(step, 'success')
    return values


def status(**changes):
    value = {'schema_version': 1, 'base_sha': BASE, 'proposal_sha': SHA, 'has_edits': True,
             'checks': {name: 'passed' for _, name in ai.CANDIDATE_CHECKS},
             'python_tests': [], 'node_tests': [], 'other_failures': 0}
    value.update(changes)
    return value


class CandidateStatus(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'tests').mkdir()
        (self.root / 'tests/test_sample.py').write_text(
            'import unittest\n\n\nclass Sample(unittest.TestCase):\n    def test_named(self):\n        pass\n')
        (self.root / 'tests/sample.test.mjs').write_text("import test from 'node:test';\ntest('named', () => {});\n")
        patcher = patch.object(ai, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def failed_list(self, value):
        path = self.root / 'build/continuous-ai/failed-tests.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def test_status_keeps_only_fixed_check_names_and_result_codes(self):
        self.failed_list({'python_tests': ['test_sample.Sample.test_named'], 'node_tests': ['tests/sample.test.mjs'],
                          'other_failures': 2})
        raw = ai.candidate_status(env(npm_test='failure', test_ui='skipped', render='cancelled',
                                      browsers='failure: <b>@here</b>', check_pages=''))
        value = ai.checked_status(raw, BASE, SHA)
        self.assertEqual(value['checks']['npm test'], 'failed')
        self.assertEqual(value['checks']['npm run test:ui'], 'not-run')
        self.assertEqual(value['checks']['continuous_render'], 'cancelled')
        self.assertEqual(value['checks']['browser setup'], 'not-run')  # unknown outcomes never pass through
        self.assertEqual(value['checks']['check_pages'], 'not-run')
        self.assertEqual(value['python_tests'], ['test_sample.Sample.test_named'])
        self.assertEqual(value['node_tests'], ['tests/sample.test.mjs'])
        self.assertLessEqual(len(raw.encode()), ai.STATUS_BYTES)
        self.assertNotIn('@', raw)

    def test_failing_test_list_is_read_only_after_npm_test_fails(self):
        self.failed_list({'python_tests': ['test_sample.Sample.test_named'], 'node_tests': [], 'other_failures': 0})
        value = json.loads(ai.candidate_status(env(check_pages='failure')))
        self.assertEqual(value['python_tests'], [])

    def test_revalidation_failure_carries_no_proposal_hash(self):
        value = json.loads(ai.candidate_status(env(apply='failure', setup_node='skipped')))
        self.assertEqual((value['proposal_sha'], value['checks']['revalidate']), ('', 'failed'))
        with self.assertRaises(ValueError):
            ai.candidate_status({**env(), 'BASE_SHA': 'not-a-sha'})

    def test_untrusted_failing_test_names_are_counted_not_copied(self):
        for name in ['test_sample.Sample.test_named\n@everyone', 'test_sample.Sample.test_missing',
                     'test_other.Sample.test_named', 'test_sample.Sample.test_named **bold**', 'x' * 5000]:
            with self.subTest(name=name[:40]):
                self.failed_list({'python_tests': [name], 'node_tests': [], 'other_failures': 0})
                raw = ai.candidate_status(env(npm_test='failure'))
                value = json.loads(raw)
                self.assertEqual((value['python_tests'], value['other_failures']), ([], 1))
                self.assertNotIn('everyone', raw)
                self.assertNotIn('bold', raw)
        for name in ['tests/../package.json', 'tests/evil.test.mjs', 'tests/sample.test.mjs @here']:
            self.failed_list({'python_tests': [], 'node_tests': [name], 'other_failures': 0})
            self.assertEqual(json.loads(ai.candidate_status(env(npm_test='failure')))['node_tests'], [])

    def test_validator_rejects_malformed_oversized_or_foreign_status(self):
        good = json.dumps(status())
        self.assertEqual(ai.checked_status(good, BASE, SHA)['checks']['npm test'], 'passed')
        nested = '[' * 2000 + ']' * 2000  # within the byte limit, past the JSON recursion limit
        cases = [json.dumps({**status(), 'extra': 1}), json.dumps({k: v for k, v in status().items() if k != 'checks'}),
                 json.dumps(status(base_sha='b' * 40)), json.dumps(status(proposal_sha='d' * 64)),
                 json.dumps(status(schema_version=True)), json.dumps(status(has_edits='yes')),
                 json.dumps(status(checks={**status()['checks'], 'npm test': 'failed: ' + HOSTILE[2]})),
                 json.dumps(status(checks={**status()['checks'], 'evil @here': 'failed'})),
                 json.dumps(status(python_tests=['test_sample.Sample.test_named', 'test_sample.Sample.test_named'])),
                 json.dumps(status(python_tests=[HOSTILE[0]])), json.dumps(status(node_tests=[HOSTILE[3]])),
                 json.dumps(status(python_tests=[['test_sample.Sample.test_named']])),
                 json.dumps(status(other_failures=True)), json.dumps(status(other_failures=-1)),
                 json.dumps(status(proposal_sha=SHA, checks={**status()['checks'], 'revalidate': 'failed'})),
                 json.dumps(status(summary='x' * ai.STATUS_BYTES)), good.replace('"has_edits":', '"has_edits":true,"has_edits":'),
                 nested, '', 'not json', '{"schema_version": NaN}']
        for raw in cases:
            with self.subTest(raw=raw[:60]):
                with self.assertRaises(ai.STATUS_ERRORS):
                    ai.checked_status(raw, BASE, SHA)
                notice = ai.candidate_notice('failure', raw, BASE, SHA)
                self.assertIn('`status-invalid`', notice)
                for text in HOSTILE + ['@here', 'evil', 'x' * 100]:
                    self.assertNotIn(text, notice)

    def test_notice_is_fixed_text_with_names_hints_and_run_link(self):
        raw = json.dumps(status(checks={**status()['checks'], 'npm test': 'failed', 'npm run test:ui': 'not-run'},
                                python_tests=['test_sample.Sample.test_named'], node_tests=['tests/sample.test.mjs'],
                                other_failures=1))
        with patch.dict(os.environ, {'GITHUB_RUN_ID': '42', 'GITHUB_REPOSITORY': 'owner/repo'}):
            notice = ai.candidate_notice('failure', raw, BASE, SHA)
        self.assertIn('`check-failed`', notice)
        self.assertIn('- `npm test`: `failed`', notice)
        self.assertIn('- `npm run test:ui`: `not-run`', notice)
        self.assertNotIn('`check_pages`', notice)  # passed checks are not listed
        self.assertIn('`test_sample.Sample.test_named`, `tests/sample.test.mjs`', notice)
        self.assertIn('Other failing tests without a trusted name: 1.', notice)
        self.assertIn('Run: https://github.com/owner/repo/actions/runs/42', notice)
        self.assertNotIn('Hint:', notice)
        self.assertNotIn('@', notice)
        with patch.dict(os.environ, {'GITHUB_RUN_ID': '42\n@here', 'GITHUB_REPOSITORY': 'owner/repo'}):
            self.assertNotIn('Run:', ai.candidate_notice('failure', raw, BASE, SHA))
        self.assertIn('`check-cancelled`', ai.candidate_notice('cancelled', raw, BASE, SHA))
        self.assertIn('`status-missing`', ai.candidate_notice('failure', None, BASE, SHA))
        for result in ['success', 'skipped', '']:
            self.assertEqual(ai.candidate_notice(result, raw, BASE, SHA), '')

    def test_fixed_hint_needs_a_failing_module_and_its_path_in_the_trusted_checkout(self):
        (self.root / 'tests/test_refgraph.py').write_text(
            'class Manuscript:\n    def test_current_book_has_no_broken_references(self):\n        pass\n')
        name = 'test_refgraph.Manuscript.test_current_book_has_no_broken_references'
        raw = json.dumps(status(checks={**status()['checks'], 'npm test': 'failed'}, python_tests=[name]))
        self.assertNotIn('Hint:', ai.candidate_notice('failure', raw, BASE, SHA))
        (self.root / 'docs').mkdir()
        (self.root / 'docs/renumber-exclusions.json').write_text('{}')
        self.assertIn('(`docs/renumber-exclusions.json`)', ai.candidate_notice('failure', raw, BASE, SHA))

    def test_longest_valid_status_and_notice_stay_within_limits(self):
        module, cls = 'test_' + 'm' * 60, 'C' + 'c' * 60
        methods = ['test_' + str(i) + 'x' * 99 for i in range(ai.MAX_NAMED_TESTS)]
        (self.root / 'tests' / (module + '.py')).write_text(
            f'class {cls}:\n' + ''.join(f'    def {name}(self):\n        pass\n' for name in methods))
        files = ['tests/' + str(i) + 'n' * 60 + '.test.mjs' for i in range(ai.MAX_NAMED_TESTS)]
        for name in files:
            (self.root / name).write_text('')
        value = status(checks={name: 'failed' for _, name in ai.CANDIDATE_CHECKS}, proposal_sha='', has_edits=False,
                       python_tests=[f'{module}.{cls}.{name}' for name in methods], node_tests=files, other_failures=9999)
        raw = json.dumps(value, separators=(',', ':'))
        self.assertEqual(ai.checked_status(raw, BASE, SHA)['other_failures'], 9999)
        with patch.dict(os.environ, {'GITHUB_RUN_ID': '9' * 20, 'GITHUB_REPOSITORY': 'o' * 100 + '/' + 'r' * 100}):
            notice = ai.candidate_notice('cancelled', raw, BASE, SHA)
        self.assertLessEqual(len(notice), ai.NOTICE_CHARS)
        self.assertEqual(notice.count('`failed`'), len(ai.CANDIDATE_CHECKS))
        with self.assertRaises(ValueError):
            ai.checked_status(json.dumps({**value, 'python_tests': value['python_tests'] + value['python_tests'][:1]}), BASE, SHA)

    def test_run_summary_covers_pass_no_edit_and_failure(self):
        passed = json.dumps(status())
        self.assertIn('Candidate check passed', ai.candidate_summary('success', passed, BASE, SHA))
        no_edits = json.dumps(status(has_edits=False, checks={name: 'not-run' for _, name in ai.CANDIDATE_CHECKS}
                                     | {'revalidate': 'passed'}))
        self.assertIn('No prose edits', ai.candidate_summary('success', no_edits, BASE, SHA))
        self.assertIn('`status-missing`', ai.candidate_summary('failure', None, BASE, SHA))

    def test_received_status_reads_a_bounded_regular_file_only(self):
        self.assertIsNone(ai.received_status())
        path = self.root / 'build/candidate-status' / ai.STATUS_FILE
        path.parent.mkdir(parents=True)
        path.write_bytes(b'\xff\xfe')
        self.assertEqual(ai.received_status(), '')
        path.write_text('x' * (ai.STATUS_BYTES * 3))
        self.assertEqual(len(ai.received_status()), ai.STATUS_BYTES + 1)
        path.unlink()
        path.symlink_to(self.root / 'tests/test_sample.py')
        self.assertEqual(ai.received_status(), '')


class FailedTests(unittest.TestCase):
    MODULE = 'test_zz_candidate_fixture'

    def test_rerun_keeps_test_ids_but_no_messages_output_or_subtest_parameters(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / 'tests').mkdir()
        (root / 'tests' / (self.MODULE + '.py')).write_text(
            'import unittest\n\n\nclass Fixture(unittest.TestCase):\n'
            '    def test_fails(self):\n'
            "        with self.subTest(text='@everyone **bold** <img src=x>'):\n"
            "            self.fail('FAIL: test_fake (evil.Module) @here')\n\n"
            '    def test_errors(self):\n'
            "        raise RuntimeError('[link](https://attacker.test)')\n\n"
            '    def test_passes(self):\n'
            '        pass\n')
        for name in ['fail.test.mjs', 'pass.test.mjs']:
            (root / 'tests' / name).write_text('')
        self.addCleanup(sys.modules.pop, self.MODULE, None)
        self.addCleanup(lambda: sys.path.remove(str(root / 'tests')) if str(root / 'tests') in sys.path else None)
        calls = []

        def node(args, cwd, timeout):
            calls.append((args, cwd))
            return type('Done', (), {'returncode': int('fail' in args[-1])})()
        with patch.object(ai, 'ROOT', root), patch.object(ai.subprocess, 'run', side_effect=node):
            named = ai.failed_tests()
        self.assertEqual(named, {'python_tests': [f'{self.MODULE}.Fixture.test_fails', f'{self.MODULE}.Fixture.test_errors'],
                                 'node_tests': ['tests/fail.test.mjs'], 'other_failures': 0})
        self.assertEqual(calls, [(['node', '--test', 'tests/fail.test.mjs'], root), (['node', '--test', 'tests/pass.test.mjs'], root)])
        text = json.dumps(named)
        for hostile in ['@', '**', '<img', 'attacker', 'evil', 'FAIL']:
            self.assertNotIn(hostile, text)


def jobs(workflow):
    body = workflow.split('\njobs:\n', 1)[1]
    blocks = re.split(r'^  (?=[a-z][a-z-]*:\n)', body, flags=re.M)
    return {block.split(':', 1)[0]: block for block in blocks if re.match(r'[a-z]', block)}


def permissions(block):
    # Block form only, exactly one `scope: read|write|none` per line. Anything else under the key fails
    # here instead of being skipped: a one-line form, a comment, quotes, extra spaces, a blank line.
    match = re.search(r'^    permissions:\n((?:      .*\n|[ \t]*\n)*)', block, re.M)
    if not match:
        raise AssertionError('job permissions must be a block of scopes')
    lines = match[1].splitlines()
    while lines and not lines[-1].strip():
        lines.pop()  # blank lines after the block end it; a blank line inside it still fails below
    granted = {}
    for line in lines:
        scope = re.fullmatch(r'      ([a-z-]+): (read|write|none)', line)
        if not scope or scope[1] in granted:
            raise AssertionError(f'unexpected permissions line: {line!r}')
        granted[scope[1]] = scope[2]
    if not granted:
        raise AssertionError('job permissions must be a block of scopes')
    return granted


def runs(block):
    return re.findall(r'^\s+run: (.*)$', block, re.M)


def steps(block):
    return re.split(r'^      - ', block.split('\n    steps:\n', 1)[1], flags=re.M)[1:]


class CandidateWorkflow(unittest.TestCase):
    def setUp(self):
        self.workflow = (REPO / '.github/workflows/continuous-ai.yml').read_text()
        self.jobs = jobs(self.workflow)

    def test_claude_action_uses_only_subscription_oauth(self):
        for forbidden in ('anthropic_api_key:', 'secrets.ANTHROPIC_API_KEY'):
            self.assertIsNone(re.search(re.escape(forbidden), self.workflow), forbidden)
        claude, = [step for step in steps(self.jobs['propose'])
                   if '        uses: anthropics/claude-code-action@' in step]
        self.assertEqual(re.findall(r'^          claude_code_oauth_token: (.+)$', claude, re.MULTILINE),
                         ['${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}'])

    def test_admission_uses_subscription_token_and_skips_when_missing(self):
        admission = self.jobs['admission']
        token, = [step for step in steps(admission) if '        id: token\n' in step]
        self.assertIn('          CLAUDE_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}\n', token)
        self.assertIn('      configured: ${{ steps.token.outputs.configured }}\n', admission)
        select, = [step for step in steps(admission) if '        id: select\n' in step]
        self.assertIn("        if: steps.token.outputs.configured == 'true'\n", select)
        self.assertIn("    if: needs.admission.outputs.configured == 'true' && "
                      "needs.admission.outputs.feedback_ready == 'true'\n", self.jobs['propose'])

        script = textwrap.dedent(token.split('        run: |\n', 1)[1])
        for value, configured in [('', 'false'), ('synthetic-test-token', 'true')]:
            with self.subTest(configured=configured), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / 'output'
                summary = Path(directory) / 'summary'
                result = subprocess.run(
                    ['bash', '-e', '-c', script], capture_output=True, check=True,
                    env={**os.environ, 'CLAUDE_TOKEN': value,
                         'GITHUB_OUTPUT': str(output), 'GITHUB_STEP_SUMMARY': str(summary)},
                )
                self.assertEqual(output.read_text(), f'configured={configured}\n')
                self.assertEqual((result.stdout, result.stderr), (b'', b''))
                if value:
                    self.assertFalse(summary.exists())
                else:
                    self.assertIn('no AI call or repository write', summary.read_text())

    def test_proposal_uses_the_turn_limit_from_prepare(self):
        claude_steps = [step for step in steps(self.jobs['propose']) if '        id: claude\n' in step]
        self.assertEqual(len(claude_steps), 1)
        args = claude_steps[0].split('          claude_args: >-\n', 1)[1]
        self.assertEqual(re.findall(r'^\s+--max-turns (.+)$', args, re.MULTILINE),
                         ['${{ steps.prepare.outputs.max_turns }}'])

    def test_claude_diagnostics_runs_only_after_failed_action_without_structured_output(self):
        propose = steps(self.jobs['propose'])
        claude, = [step for step in propose if '        id: claude\n' in step]
        diagnostic, = [step for step in propose if '        id: claude-diagnostics\n' in step]
        capture, = [step for step in propose if 'python3 tools/continuous_ai.py capture' in step]
        self.assertLess(propose.index(claude), propose.index(diagnostic))
        self.assertLess(propose.index(diagnostic), propose.index(capture))
        self.assertEqual(diagnostic.splitlines()[1:], [
            '        id: claude-diagnostics',
            "        if: ${{ failure() && steps.claude.outcome == 'failure' && steps.claude.outputs.structured_output == '' }}",
            '        continue-on-error: true',
            '        env:',
            '          CLAUDE_EXECUTION_FILE: ${{ steps.claude.outputs.execution_file }}',
            '        run: python3 tools/claude_failure_diagnostics.py',
        ])
        self.assertIn("          show_full_output: 'false'\n", claude)
        self.assertIn("          display_report: 'false'\n", claude)

    def test_restricted_proposal_loads_explicit_settings(self):
        claude, = [step for step in steps(self.jobs['propose']) if '        id: claude\n' in step]
        args = claude.split('          claude_args: >-\n', 1)[1]
        self.assertEqual(re.findall(r'^\s+--settings (.+)$', args, re.MULTILINE),
                         ['.github/continuous-ai/settings.json'])

    def test_proposal_settings_block_reads_outside_working_directories(self):
        settings = json.loads((REPO / '.github/continuous-ai/settings.json').read_text())
        self.assertIs(settings['permissions'].get('blockReadsOutsideWorkingDirectories'), True)

    def test_proposal_uses_the_tool_policy_from_prepare(self):
        mode = "${{ github.event_name == 'workflow_run' && 'feedback' || inputs.mode || 'research' }}"
        for job in ('admission', 'propose'):
            self.assertEqual(re.findall(r'^\s+MODE: (.+)$', self.jobs[job], re.MULTILINE), [mode])

        propose_steps = steps(self.jobs['propose'])
        prepare, = [step for step in propose_steps if '        id: prepare\n' in step]
        claude, = [step for step in propose_steps if '        id: claude\n' in step]
        self.assertLess(propose_steps.index(prepare), propose_steps.index(claude))
        self.assertEqual(runs(prepare), ['python3 tools/continuous_ai.py prepare'])
        args = claude.split('          claude_args: >-\n', 1)[1]
        allowed = "\"${{ steps.prepare.outputs.tools || 'Read,Glob,Grep' }}\""
        disallowed = ("\"${{ steps.prepare.outputs.disallowed_tools || "
                      "'mcp__*,Bash,Write,Edit,NotebookEdit,Agent,Task,WebSearch,WebFetch' }}\"")
        for flag, expression in (
            ('tools', allowed), ('allowedTools', allowed), ('disallowedTools', disallowed),
        ):
            with self.subTest(flag=flag):
                self.assertEqual(re.findall(rf'^\s+--{flag} (.+)$', args, re.MULTILINE), [expression])

    def test_candidate_check_stays_read_only_and_always_uploads_its_status(self):
        block = self.jobs['candidate-check']
        self.assertEqual(permissions(block), {'contents': 'read'})
        for forbidden in ['secrets.', 'github.token', 'GH_TOKEN', ': write', 'write-all']:
            self.assertNotIn(forbidden, block)
        for step, _ in ai.CANDIDATE_CHECKS:
            self.assertEqual(block.count(f'id: {step}\n'), 1, step)
            self.assertIn(f'OUTCOME_{step.upper()}: ${{{{ steps.{step}.outcome }}}}\n', block)
        record = block.split('- name: Record fixed-format check status\n', 1)[1]
        self.assertTrue(record.startswith('        if: always()\n'))
        self.assertIn('run: python3 tools/continuous_ai.py candidate-status\n', record)
        upload = record.split('name: continuous-candidate-status\n', 1)
        self.assertIn('        if: always()\n', upload[0].rsplit('- uses:', 1)[1])
        self.assertTrue(upload[1].startswith('          path: build/continuous-ai/candidate-status.json\n'))
        self.assertIn("if: ${{ !cancelled() && steps.npm_test.outcome == 'failure' }}\n        continue-on-error: true\n"
                      '        run: python3 tools/continuous_ai.py failed-tests\n', block)

    def test_no_check_step_or_the_job_continues_on_error(self):
        # A failing check must fail candidate-check; continue-on-error on it would let draft run on a failed candidate.
        block = self.jobs['candidate-check']
        self.assertEqual(block.count('continue-on-error'), 1)
        lenient = [step for step in steps(block) if 'continue-on-error' in step]
        self.assertEqual(len(lenient), 1)
        self.assertIn('run: python3 tools/continuous_ai.py failed-tests\n', lenient[0])
        self.assertNotIn('id:', lenient[0])  # not one of CANDIDATE_CHECKS
        for step, _ in ai.CANDIDATE_CHECKS:
            with self.subTest(step=step):
                checked = [item for item in steps(block) if f'id: {step}\n' in item]
                self.assertEqual(len(checked), 1)
                self.assertNotIn('continue-on-error', checked[0])

    def test_draft_still_needs_a_passing_candidate_check(self):
        block = self.jobs['draft']
        self.assertIn('needs: [propose, candidate-check]\n', block)
        self.assertIn("if: needs.candidate-check.outputs.has_edits == 'true'\n", block)
        self.assertNotIn('always()', block)
        self.assertNotIn('cancelled()', block)

    def test_draft_reads_only_the_proposal_artifact(self):
        # The candidate status left a job that ran candidate code; only the report jobs read it, after validation.
        block = self.jobs['draft']
        downloads = [step for step in steps(block) if 'download-artifact' in step]
        self.assertEqual(len(downloads), 1)
        self.assertIn('\n        with:\n          name: continuous-proposal\n          path: build/continuous-ai\n', downloads[0])
        self.assertNotIn('pattern:', downloads[0])  # a download without one fixed name takes every artifact
        self.assertNotIn('candidate-status', block)
        self.assertEqual(runs(block), ['|', '|', 'python3 tools/continuous_ai.py draft'])

    def test_report_jobs_run_after_failure_with_trusted_code_and_least_privilege(self):
        expected = {'candidate-summary': ({'contents': 'read'}, 'candidate-summary'),
                    'feedback-report': ({'contents': 'read', 'issues': 'write'}, 'review-feedback')}
        for name, (granted, command) in expected.items():
            with self.subTest(job=name):
                block = self.jobs[name]
                self.assertIn('needs: [propose, candidate-check]\n', block)
                # A run a person cancels must not post: !cancelled(), never always().
                self.assertIn("if: ${{ !cancelled() && needs.propose.result == 'success'", block)
                self.assertNotIn('always()', block)
                self.assertIn('CANDIDATE_RESULT: ${{ needs.candidate-check.result }}\n', block)
                self.assertEqual(permissions(block), granted)
                self.assertIn('ref: ${{ needs.propose.outputs.base_sha }}\n          persist-credentials: false\n', block)
                self.assertIn('continue-on-error: true\n        with:\n          name: continuous-candidate-status\n'
                              '          path: build/candidate-status\n', block)
                self.assertEqual(runs(block), ['python3 tools/continuous_ai.py ' + command])
                self.assertNotIn('npm', block)
                self.assertNotIn('node ', block)
                self.assertNotIn('secrets.', block)

    def test_permissions_parser_counts_or_rejects_every_spelling_of_write(self):
        # YAML grants write for each of these; the parser must report the write or fail, never drop it.
        block = 'propose:\n    permissions:\n      contents: read\n      issues: read\n\n    env:\n'
        self.assertEqual(permissions(block), {'contents': 'read', 'issues': 'read'})
        for old, new in [('issues: read\n', 'issues: write # sync labels\n'), ('contents: read\n', 'contents:  write\n'),
                         ('contents: read\n', "contents: 'write'\n"), ('issues: read\n', 'issues: read\n\n      actions: write\n'),
                         ('contents: read\n', 'contents: write\n')]:
            with self.subTest(new=new):
                try:
                    granted = permissions(block.replace(old, new))
                except AssertionError:
                    continue
                self.assertIn('write', granted.values())

    def test_only_the_report_and_draft_writers_hold_write_scopes(self):
        writers = {name: {scope for scope, level in permissions(block).items() if level == 'write'}
                   for name, block in self.jobs.items() if '\n    permissions:' in block}
        self.assertEqual({name: scopes for name, scopes in writers.items() if scopes},
                         {'draft': {'contents', 'pull-requests'}, 'feedback-report': {'issues'},
                          'research-report': {'issues'}})


if __name__ == '__main__':
    unittest.main()
