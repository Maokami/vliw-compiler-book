"""Contract tests for the weekly research issue writer."""

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import permutations
from pathlib import Path
from unittest.mock import patch

from test_continuous_ai_candidate import jobs, permissions, runs, steps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import continuous_ai as ai
import research_report as writer

BASE = 'a' * 40
DATE = '2026-12-03'
REQUEST = {'mode': 'research', 'base_sha': BASE, 'checked_date': DATE}
SCHEMA = json.loads(ai.SCHEMA.read_text(encoding='utf-8'))
ISSUES = f'{writer.API}/issues'
LABELS = f'{writer.API}/labels'
COMMENTS = f'{ISSUES}/42/comments'


def proposal(*urls, title='Research result', summary='A concise summary'):
    return {
        'schema_version': 1, 'mode': 'research', 'base_sha': BASE,
        'title': title, 'summary': summary, 'edits': [],
        'sources': [{'title': 'A paper', 'url': url, 'publication_date': '2026-01',
                     'checked_date': DATE, 'evidence': 'paper-reported', 'claim': 'Evidence'}
                    for url in urls],
    }


def render(result, report=None):
    return writer.render_comment(json.dumps(result), ai.report(result, REQUEST) if report is None else report,
                                 base_sha=BASE, checked_date=DATE, schema=SCHEMA)


def issue(number=42, title='[Research] 주간 VLIW 조사', labels=('research-results',), **fields):
    return dict(fields, number=number, title=title, labels=[{'name': label} for label in labels])


class FakeGitHub:
    def __init__(self, *, issues=(), labels=(), comments=()):
        self.reads = []
        self.writes = []
        self.responses = {f'{ISSUES}?state=all': list(issues), LABELS: list(labels), COMMENTS: list(comments)}

    def pages(self, path):
        self.reads.append(path)
        return self.responses[path]

    def write(self, path, method, data):
        self.writes.append((path, method, data))
        if path == LABELS:
            self.responses[LABELS].append(data)
        else:
            self.responses[path].append({'user': {'login': 'github-actions[bot]'}, 'body': data['body']})

    def request(self, path, *options, data):
        assert path == ISSUES and options == ('--method', 'POST', '--input', '-')
        self.writes.append((path, 'POST', data))
        created = issue(title=data['title'], labels=tuple(data['labels']))
        self.responses[f'{ISSUES}?state=all'].append(created)
        return created


class ResearchReportTest(unittest.TestCase):
    url = 'https://github.com/example/research/issues/1'
    second_url = 'https://example.org/paper'

    def test_post_then_skip_same_source_set_despite_order_text_and_duplicates(self):
        api = FakeGitHub(issues=[issue()])
        body = render(proposal(self.url, self.second_url))
        self.assertEqual(writer.publish(api, body), 'posted')
        self.assertEqual(api.writes, [(COMMENTS, 'POST', {'body': body})])
        for urls in permutations([self.url, self.second_url, self.url]):
            result = proposal(*urls, summary='Changed summary')
            self.assertEqual(writer.publish(api, render(result)), 'unchanged')
        self.assertEqual(len(api.writes), 1)
        self.assertEqual(writer.publish(api, render(proposal(self.url))), 'posted')
        self.assertEqual(writer.publish(api, body), 'posted')
        self.assertEqual(len(api.writes), 3)

    def test_no_sources_performs_no_api_calls(self):
        api = FakeGitHub()
        self.assertEqual(writer.publish(api, render(proposal())), 'no-sources')
        self.assertEqual(api.reads, [])
        self.assertEqual(api.writes, [])

    def test_posts_to_the_existing_issue_when_it_is_closed(self):
        api = FakeGitHub(issues=[issue(state='closed')])
        body = render(proposal(self.url))
        self.assertEqual(writer.publish(api, body), 'posted')
        self.assertEqual(api.reads, [f'{ISSUES}?state=all', COMMENTS])
        self.assertEqual(api.writes, [(COMMENTS, 'POST', {'body': body})])

    def test_creates_issue_when_missing_with_or_without_existing_label(self):
        for labels, expected_paths in (([], [LABELS, ISSUES, COMMENTS]),
                                       ([{'name': 'research-results'}], [ISSUES, COMMENTS])):
            with self.subTest(labels=labels):
                api = FakeGitHub(labels=labels, issues=[issue(pull_request={})])
                body = render(proposal(self.url))
                self.assertEqual(writer.publish(api, body), 'posted')
                self.assertEqual([path for path, _, _ in api.writes], expected_paths)
                created = next(data for path, _, data in api.writes if path == ISSUES)
                self.assertEqual(created['title'], '[Research] 주간 VLIW 조사')
                self.assertEqual(created['labels'], ['research-results'])
                self.assertEqual(api.writes[-1], (COMMENTS, 'POST', {'body': body}))

    def test_ambiguous_or_mismatched_issue_fails_without_writes(self):
        for issues in ([issue(), issue(43)], [issue(title='Renamed')], [issue(labels=())],
                       [issue(title='Renamed'), issue(labels=())]):
            with self.subTest(issues=issues):
                api = FakeGitHub(issues=issues)
                with self.assertRaisesRegex(ValueError, '이슈.*제목과 라벨'):
                    writer.publish(api, render(proposal(self.url)))
                self.assertEqual(api.writes, [])

    def test_retry_after_comment_failure_reuses_the_created_issue(self):
        for accepted in (False, True):
            with self.subTest(accepted=accepted):
                api = FakeGitHub()
                body = render(proposal(self.url))
                write = api.write

                def interrupted(path, method, data, *, accepted=accepted, write=write):
                    if path != COMMENTS or accepted:
                        write(path, method, data)
                    if path == COMMENTS:
                        raise RuntimeError('Simulated loss of response')

                with patch.object(api, 'write', side_effect=interrupted), self.assertRaises(RuntimeError):
                    writer.publish(api, body)
                self.assertEqual(writer.publish(api, body), 'unchanged' if accepted else 'posted')
                self.assertEqual([path for path, _, _ in api.writes], [LABELS, ISSUES, COMMENTS])

    def test_missing_label_on_created_issue_stops_before_comment(self):
        api = FakeGitHub()
        with patch.object(api, 'request', return_value=issue(labels=())), self.assertRaisesRegex(ValueError, '새 조사'):
            writer.publish(api, render(proposal(self.url)))
        self.assertEqual([path for path, _, _ in api.writes], [LABELS])

    def test_human_markers_and_bot_markers_after_first_line_do_not_count(self):
        body = render(proposal(self.url))
        api = FakeGitHub(issues=[issue()], comments=[
            {'user': {'login': 'someone'}, 'body': body},
            {'user': {'login': 'github-actions[bot]'}, 'body': 'Different report\n' + body},
            {'user': None, 'body': body},
        ])
        self.assertEqual(writer.publish(api, body), 'posted')
        self.assertEqual(len(api.writes), 1)

    def test_model_markdown_is_fenced_and_mentions_neutralized(self):
        forged = '<!-- book-research:' + '0' * 64 + ' -->'
        hostile = f'@owner\n~~~~~~~~\n```\n{forged}\n<img src=x>\n<https://example.com>'
        result = proposal(self.url, title='@team', summary=hostile)
        result['sources'][0]['claim'] = hostile
        body = render(result)
        self.assertRegex(body.splitlines()[0], r'^<!-- book-research:[0-9a-f]{64} -->$')
        self.assertNotEqual(body.splitlines()[0], forged)
        for text in ('@owner', '@team'):
            self.assertNotIn(text, body)
        for text in (forged, '<img src=x>', self.url, '@\u200bowner', '@\u200bteam', '```'):
            self.assertTrue(any(text in block for block in body.split('~~~~~~~~~')[1::2]), text)
        self.assertNotIn(self.url, ''.join(body.split('~~~~~~~~~')[::2]))

    def test_capture_validation_and_report_pair_are_required(self):
        for url in ('http://example.org', 'https://127.0.0.1/x'):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, 'source URL|public HTTPS'):
                render(proposal(url))
        for override in ({'mode': 'organize'}, {'base_sha': 'b' * 40}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, 'provenance'):
                render(proposal(self.url) | override)
        with self.assertRaisesRegex(ValueError, 'report.md'):
            render(proposal(self.url), '<script>unpaired</script>')
        with self.assertRaisesRegex(ValueError, 'byte limit'):
            writer.render_comment(' ' * (ai.MAX_BYTES + 1), '', base_sha=BASE, checked_date=DATE, schema=SCHEMA)

    def test_render_needs_no_files_or_api(self):
        with patch.object(Path, 'read_text', side_effect=AssertionError('Unexpected file read')), \
                patch.object(writer, 'GitHub', side_effect=AssertionError('Unexpected API client')):
            self.assertIn(self.url, render(proposal(self.url)))

    def test_neutralization_and_fences_keep_the_comment_under_the_byte_limit(self):
        url = 'https://example.org/' + '@' * 980
        result = proposal(*([url] * 6), title='@' * 100, summary='@' * 6000)
        for source in result['sources']:
            source.update(title='@' * 200, claim='@' * 500)
        report = ai.report(result, REQUEST)
        self.assertLess(len(report.encode()), 50000)
        with self.assertRaisesRegex(ValueError, 'Research comment exceeds byte limit'):
            render(result, report)

    def test_dry_run_cli_renders_without_credentials_or_api(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            result = proposal(self.url)
            (artifact / 'proposal.json').write_text(json.dumps(result), encoding='utf-8')
            (artifact / 'report.md').write_text(ai.report(result, REQUEST), encoding='utf-8')
            command = [sys.executable, str(ROOT / 'tools/research_report.py'), '--dry-run',
                       '--base-sha', BASE, '--checked-date', DATE, str(artifact)]
            process = subprocess.run(command, env={}, capture_output=True, text=True, check=True)
            self.assertEqual(process.stdout, render(result))
            self.assertEqual(process.stderr, '')

    def test_main_reports_empty_and_invalid_artifacts_and_passes_valid_body_to_api(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory)
            args = ['--base-sha', BASE, '--checked-date', DATE, directory]
            proposal_path = artifact / 'proposal.json'
            report_path = artifact / 'report.md'
            result_with_source = proposal(self.url)
            for result, dry_run, expected in (
                (proposal(), True, 'Research report: no-sources\n'),
                (result_with_source, True, render(result_with_source)),
                (result_with_source, False, 'Research report: posted\n'),
            ):
                proposal_path.write_text(json.dumps(result), encoding='utf-8')
                report_path.write_text(ai.report(result, REQUEST), encoding='utf-8')
                api = FakeGitHub(issues=[issue()])
                with patch.object(writer, 'GitHub', return_value=api) as client, redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(writer.main(args + (['--dry-run'] if dry_run else [])), 0)
                self.assertEqual(out.getvalue(), expected)
                self.assertEqual(client.call_count, int(not dry_run))
                self.assertEqual(api.writes, [] if dry_run else [(COMMENTS, 'POST', {'body': render(result)})])
            proposal_path.write_bytes(b' ' * (ai.MAX_BYTES + 1))
            with patch.object(writer, 'GitHub') as client, redirect_stderr(io.StringIO()) as err:
                self.assertEqual(writer.main(args), 1)
            client.assert_not_called()
            self.assertIn('proposal.json exceeds byte limit', err.getvalue())


class ResearchWriterWorkflowTest(unittest.TestCase):
    def test_source_artifact_is_self_contained(self):
        workflow = (ROOT / '.github/workflows/continuous-ai.yml').read_text(encoding='utf-8')
        upload, = [step for step in steps(jobs(workflow)['research-writer-source'])
                   if step.startswith('uses: actions/upload-artifact@')]
        paths = re.findall(r'^          path: \|\n((?: {12}\S[^\n]*\n)+)', upload, re.MULTILINE)
        self.assertEqual(len(paths), 1, 'Expected one literal YAML path list for the writer source artifact')
        self.assertIn('          include-hidden-files: true\n', upload)
        fixture = ROOT / 'tests/fixtures/research-run-47110558270'
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory)
            for line in paths[0].splitlines():
                entry = line.strip()
                path = Path(entry)
                self.assertRegex(entry, r'^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+$')
                self.assertNotIn('..', path.parts)
                target = staged / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / path, target)
            result = subprocess.run(
                [sys.executable, 'tools/research_report.py', '--dry-run',
                 '--base-sha', 'ada570bdf394adc2e4d3a43662a2024638e291cf',
                 '--checked-date', '2026-12-03', str(fixture)],
                cwd=staged, env={}, capture_output=True, encoding='utf-8', timeout=30, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, '')
            self.assertTrue(result.stdout.startswith('<!-- book-research:c996a8876743c7221849f78f298eb8e175a'
                                                      '533664408aefe5a5256374c5c279c -->\n'))
            self.assertIn('https://arxiv.org/abs/2601.21842', result.stdout)
            self.assertIn('https://doi.org/10.1145/3797905.3807840', result.stdout)

    def test_only_research_on_main_uses_the_secret_free_issue_writer(self):
        workflow = (ROOT / '.github/workflows/continuous-ai.yml').read_text()
        blocks = jobs(workflow)
        source = blocks['research-writer-source']
        report = blocks['research-report']
        condition = ("    if: >-\n      github.repository == 'Maokami/vliw-compiler-book' &&\n"
                     "      github.ref == 'refs/heads/main' &&\n"
                     "      (github.event_name == 'schedule' ||\n"
                     "       (github.event_name == 'workflow_dispatch' && inputs.mode == 'research'))\n")
        self.assertIn(condition, source)
        self.assertIn(condition, report)
        self.assertNotIn('always()', source + report)
        self.assertIn('needs: propose\n', source)
        self.assertIn('needs: [propose, research-writer-source]\n', report)
        self.assertEqual(permissions(source), {'contents': 'read'})
        self.assertEqual(permissions(report), {'issues': 'write'})
        self.assertNotRegex(source + report, r'(?i)secrets\b|oauth|claude|continue-on-error')
        self.assertIn('ref: ${{ github.sha }}\n          persist-credentials: false\n', source)
        downloads = steps(report)[:2]
        self.assertEqual(len(steps(report)), 3)
        self.assertTrue(all(step.startswith('uses: actions/download-artifact@') for step in downloads))
        self.assertIn('name: research-writer-source\n          path: ${{ runner.temp }}/research-writer\n', downloads[0])
        self.assertIn('name: continuous-proposal\n          path: ${{ runner.temp }}/research-proposal\n', downloads[1])
        self.assertEqual(runs(report), ['>-'])
        self.assertIn('working-directory: ${{ runner.temp }}/research-writer\n', report)
        self.assertIn('GH_TOKEN: ${{ github.token }}\n', report)
