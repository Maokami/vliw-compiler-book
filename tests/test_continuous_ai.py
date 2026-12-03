"""Security boundaries and bounded draft API behavior; no network or Claude calls."""
import copy
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

spec = importlib.util.spec_from_file_location('continuous_ai', Path(__file__).resolve().parents[1] / 'tools/continuous_ai.py')
ai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ai)
BASE = 'a' * 40
CHAPTER = 'course/ch01-ilp.html'
REQUEST = {'mode': 'edit', 'chapter': CHAPTER, 'task': 'Clarify prose', 'base_sha': BASE, 'checked_date': '2026-11-13'}
LOCAL_TOOLS = 'Read,Glob,Grep'
WEB_TOOLS = 'WebSearch,WebFetch'
DENIED_TOOLS = 'mcp__*,Bash,Write,Edit,NotebookEdit,Agent,Task'


def result(before='기존 문장이다.', after='명확한 문장이다.'):
    return {'schema_version': 1, 'mode': 'edit', 'base_sha': BASE, 'title': '문장 교정',
            'summary': '검토용 제안이다.', 'sources': [], 'edits': [{'before': before, 'after': after}]}


class ResearchBudget(unittest.TestCase):
    def test_research_prompt_and_docs_match_the_budget(self):
        prompt = (ai.ROOT / '.github/continuous-ai/PROMPT.md').read_text()
        research = prompt.partition('\n## research\n')[2].partition('\n## ')[0]
        budget_key = 'research_budget'
        self.assertIn(f'`{budget_key}`', research)

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(ai, 'OUT', out), patch.object(ai.subprocess, 'check_output', return_value=BASE + '\n'), \
                    patch.object(ai, 'require_current_main'), patch.object(ai, 'outputs'):
                ai.prepare(dict(REQUEST, mode='research', chapter=''))
            request = json.loads((out / 'request.json').read_text())
            self.assertIn(budget_key, request)

        budget = ai.RESEARCH_BUDGET
        docs = (ai.ROOT / 'docs/continuous-ai.md').read_text()
        self.assertIn(
            f'\n예약·수동 research는 전체 도구 호출 {budget["tool_calls"]}회'
            f'(검색 최대 {budget["web_searches"]}회, 원문 조회 최대 {budget["web_fetches"]}회)를\n',
            docs,
        )
        self.assertIn(f'\n남은 질문은 요약에 적는다. 전체 {ai.RESEARCH_MAX_TURNS}턴 중 조사 뒤의 여유는', docs)

    def test_prepare_and_capture_bounded_weekly_research(self):
        base = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ai.ROOT, text=True).strip()
        env = {'MODE': 'research', 'BASE_SHA': base, 'CHECKED_DATE': '2026-11-29',
               'TASK': 'Recent primary sources relevant to VLIW scheduling and the textbook machine assumptions'}
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            with patch.object(ai, 'OUT', out), patch.object(ai, 'github', return_value={'object': {'sha': base}}):
                with patch.dict(os.environ, dict(env, GITHUB_OUTPUT=str(out / 'outputs')), clear=True), \
                        patch.object(sys, 'argv', ['continuous_ai.py', 'prepare']):
                    ai.main()
                request = json.loads((out / 'request.json').read_text())
                outputs = dict(line.split('=', 1) for line in (out / 'outputs').read_text().splitlines())
                self.assertEqual(request['chapter'], '')
                self.assertEqual(request['research_budget'], {'tool_calls': 11, 'web_searches': 2, 'web_fetches': 3})
                self.assertEqual(outputs['max_turns'], '16')
                self.assertEqual(outputs.get('tools'), f'{LOCAL_TOOLS},{WEB_TOOLS}')
                self.assertEqual(outputs.get('disallowed_tools'), DENIED_TOOLS)
                source = {'title': 'LLVM MachinePipeliner', 'url': 'https://llvm.org/docs/CodeGenerator.html',
                          'publication_date': '', 'checked_date': request['checked_date'],
                          'evidence': 'primary-source-checked', 'claim': 'Compare the scheduler with the textbook model.'}
                partial = dict(result(), mode='research', base_sha=base, edits=[], sources=[source],
                               summary='확인한 자료 한 건을 기록한다. 나머지 후보의 확인은 다음 조사로 넘긴다.')
                with patch.dict(os.environ, dict(env, AI_RESULT=json.dumps(partial)), clear=True), \
                        patch.object(sys, 'argv', ['continuous_ai.py', 'capture']):
                    ai.main()
                self.assertEqual(json.loads((out / 'proposal.json').read_text()), partial)
                self.assertIn(source['url'], (out / 'report.md').read_text())

    def test_prepare_tools_and_turn_limit_for_other_modes(self):
        snapshot = {'id': 'example-feedback'}
        for mode, tools, denied in (
            ('edit', f'{LOCAL_TOOLS},{WEB_TOOLS}', DENIED_TOOLS),
            ('organize', LOCAL_TOOLS, f'{DENIED_TOOLS},{WEB_TOOLS}'),
            ('feedback', LOCAL_TOOLS, f'{DENIED_TOOLS},{WEB_TOOLS}'),
            ('unknown', LOCAL_TOOLS, f'{DENIED_TOOLS},{WEB_TOOLS}'),
        ):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                request = dict(REQUEST, mode=mode, feedback_issue=42, feedback_sha='b' * 64)
                with patch.object(ai, 'OUT', out), patch.object(ai.subprocess, 'check_output', return_value=BASE + '\n'), \
                        patch.object(ai, 'require_current_main'), patch.object(ai, 'github', return_value=[]), \
                        patch.object(ai, 'feedback_issue',
                                     return_value=({'number': 42}, snapshot, request['feedback_sha'])), \
                        patch.object(ai, 'feedback_reviewed', return_value=False), \
                        patch.dict(os.environ, {'GITHUB_OUTPUT': str(out / 'outputs')}):
                    ai.prepare(request)
                self.assertEqual(json.loads((out / 'request.json').read_text()), request)
                outputs = dict(line.split('=', 1) for line in (out / 'outputs').read_text().splitlines())
                self.assertEqual(outputs.get('max_turns'), '12')
                self.assertEqual(outputs.get('tools'), tools)
                self.assertEqual(outputs.get('disallowed_tools'), denied)


class ProposalPolicy(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / 'course').mkdir()
        self.target = self.root / CHAPTER
        self.root_patch = patch.object(ai, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.addCleanup(self.temp.cleanup)
        self.write('<p>기존 문장이다.</p>')

    def write(self, inner):
        self.target.write_text('<html><article class="content book">' + inner + '</article></html>')

    def test_valid_prose_is_escaped_and_one_file_patch(self):
        updated, diff = ai.candidate(result(after='A & B의 문장이다.'), REQUEST)
        self.assertIn('A &amp; B의 문장이다.', updated)
        self.assertTrue(diff.startswith('--- a/' + CHAPTER + '\n+++ b/' + CHAPTER))
        self.assertIn('기존 문장이다.', self.target.read_text())  # validation alone never writes

    def test_script_style_attributes_comments_and_code_rejected(self):
        for inner in ['<script>기존 문장이다.</script>', '<style>기존 문장이다.</style>',
                      '<p title="기존 문장이다.">다른 문장</p>', '<!-- 기존 문장이다. -->',
                      '<pre>기존 문장이다.</pre>', '<code>기존 문장이다.</code>',
                      '<svg><text>기존 문장이다.</text></svg>', '<template>기존 문장이다.</template>',
                      '<textarea>기존 문장이다.</textarea>']:
            with self.subTest(inner=inner):
                self.write(inner)
                with self.assertRaises(ValueError):
                    ai.candidate(result(), REQUEST)

    def test_quote_outside_book_article_rejected(self):
        self.target.write_text('<p>기존 문장이다.</p>')
        with self.assertRaises(ValueError):
            ai.candidate(result(), REQUEST)

    def test_missing_ambiguous_and_overlapping_quotes_rejected(self):
        for inner in ['<p>다른 문장이다.</p>', '<p>기존 문장이다.</p><p>기존 문장이다.</p>']:
            self.write(inner)
            with self.assertRaises(ValueError):
                ai.candidate(result(), REQUEST)
        self.write('<p>기존 문장이다.</p>')
        output = result()
        output['edits'].append({'before': '문장이다.', 'after': '설명이다.'})
        with self.assertRaisesRegex(ValueError, 'Overlapping'):
            ai.candidate(output, REQUEST)

    def test_markup_entity_boundaries_and_new_numbers_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Markup'):
            ai.candidate(result(after='<script>alert(1)</script>'), REQUEST)
        self.write('<p>A &amp; B</p>')
        with self.assertRaises(ValueError):
            ai.candidate(result('A &amp; B', 'C & D'), REQUEST)
        self.write('<p>지연은 3 cycle이다.</p>')
        with self.assertRaisesRegex(ValueError, 'Numeric'):
            ai.candidate(result('지연은 3 cycle이다.', '지연은 4 cycle이다.'), REQUEST)
        ai.candidate(result('지연은 3 cycle이다.', '결과 지연은 3 cycle이다.'), REQUEST)

    def test_bounded_schema_and_json(self):
        ai.validate_result(result(), REQUEST)
        for mutate in [lambda r: r.update(extra='unexpected'),
                       lambda r: r.update(schema_version=True),
                       lambda r: r.update(base_sha='b' * 40),
                       lambda r: r.update(summary='x' * 6001),
                       lambda r: r.update(edits=r['edits'] * 5),
                       lambda r: r['edits'][0].update(path='../../danger')]:
            output = result()
            mutate(output)
            with self.assertRaises(ValueError):
                ai.validate_result(output, REQUEST)
        with self.assertRaises(ValueError):
            ai.load_json('{"mode":"edit","mode":"research"}')
        with self.assertRaises(ValueError):
            ai.load_json(' ' * (ai.MAX_BYTES + 1))

    def test_nonedit_cannot_modify(self):
        for mode in ['research', 'organize']:
            request = dict(REQUEST, mode=mode)
            with self.assertRaises(ValueError):
                ai.validate_result(dict(result(), mode=mode), request)

    def test_sources_have_dates_and_public_https_urls(self):
        output = result()
        source = {'title': 'Primary source', 'url': 'https://example.org/paper', 'publication_date': '2026-11-01',
                  'checked_date': REQUEST['checked_date'], 'evidence': 'proposal', 'claim': 'Model assumption requires review.'}
        output['sources'] = [source]
        ai.validate_result(output, REQUEST)
        for key, value in [('url', 'file:///etc/passwd'), ('url', 'https://127.0.0.1/paper'),
                           ('url', 'https://user:secret@example.org/paper'), ('checked_date', '2026-11-12'),
                           ('publication_date', '2026-02-31')]:
            invalid = copy.deepcopy(output)
            invalid['sources'][0][key] = value
            with self.assertRaises(ValueError):
                ai.validate_result(invalid, REQUEST)

    def test_publication_dates_preserve_known_precision(self):
        output = result()
        source = {'title': 'Primary source', 'url': 'https://example.org/paper',
                  'publication_date': '2026-08', 'checked_date': REQUEST['checked_date'],
                  'evidence': 'unverified', 'claim': 'Publication month is known; day is unknown.'}
        output['sources'] = [source]
        for date in ['', '2026', '2026-08', '2024-02-29', '2026-08-01']:
            with self.subTest(date=date):
                source['publication_date'] = date
                checked = ai.validate_result(output, REQUEST)
                self.assertEqual(checked['sources'][0]['publication_date'], date)
        for date in ['0000', '0000-08', '2026-00', '2026-13', '2026-2',
                     '2026-02-29', '2026-08-32', '2026-08-00', '2026/08', 'unknown']:
            with self.subTest(date=date):
                source['publication_date'] = date
                with self.assertRaises(ValueError):
                    ai.validate_result(output, REQUEST)

    def test_hostile_chapter_paths_rejected(self):
        env = {'MODE': 'edit', 'BASE_SHA': BASE, 'TASK': 'Clarify prose'}
        for path in ['../course/ch01-ilp.html', 'course/../package.json', '.github/workflows/check.yml',
                     'course/ch01-ilp.html\ncourse/ch02-machine.html', '/tmp/ch01-ilp.html', 'course/assets/course.js']:
            with patch.dict(os.environ, dict(env, CHAPTER=path), clear=True):
                with self.assertRaises(ValueError):
                    ai.request_from_env()
        self.target.unlink()
        self.target.symlink_to('/tmp/untrusted')
        with patch.dict(os.environ, dict(env, CHAPTER=CHAPTER), clear=True):
            with self.assertRaises(ValueError):
                ai.request_from_env()

    def test_line_limit(self):
        before = '\n'.join('word' + chr(65 + i % 26) for i in range(45))
        self.write('<p>' + before + '</p>')
        with self.assertRaisesRegex(ValueError, 'changed lines'):
            ai.candidate(result(before, before.replace('word', 'text')), REQUEST)

    def test_replacement_byte_budget(self):
        output = result()
        output['edits'] = [{'before': chr(65 + i) + '한' * 1000,
                            'after': chr(65 + i) + '글' * 1000} for i in range(4)]
        self.write(''.join('<p>' + edit['before'] + '</p>' for edit in output['edits']))
        with self.assertRaisesRegex(ValueError, '12 KB'):
            ai.candidate(output, REQUEST)

    def test_duplicate_run_branch_prevents_another_pr(self):
        env = {'CHECKED_PROPOSAL_SHA': ai.fingerprint(result()), 'GITHUB_RUN_ID': '123'}
        with patch.dict(os.environ, env), patch.object(ai, 'github', return_value={'object': {'sha': BASE}}) as api:
            with self.assertRaisesRegex(ValueError, 'already has a branch'):
                ai.draft(result(), REQUEST, ai.candidate(result(), REQUEST))
            self.assertTrue(all(len(call.args) == 1 for call in api.call_args_list))

    def test_stale_main_and_unchecked_fingerprint_stop_before_writes(self):
        proposed = ai.candidate(result(), REQUEST)
        with patch.dict(os.environ, {'CHECKED_PROPOSAL_SHA': 'bad'}), patch.object(ai, 'github') as api:
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                ai.draft(result(), REQUEST, proposed)
            api.assert_not_called()
        with patch.dict(os.environ, {'CHECKED_PROPOSAL_SHA': ai.fingerprint(result())}), \
                patch.object(ai, 'github', return_value={'object': {'sha': 'b' * 40}}) as api:
            with self.assertRaisesRegex(ValueError, 'main advanced'):
                ai.draft(result(), REQUEST, proposed)
            self.assertEqual([call.args for call in api.call_args_list], [('/git/ref/heads/main',)])

    def test_draft_writes_one_file_new_branch_and_draft_pr_only(self):
        calls = []
        def api(path, data=None):
            calls.append((path, data))
            if path == '/git/ref/heads/main':
                return {'object': {'sha': BASE}}
            if path == '/git/ref/heads/continuous-ai/123':
                raise HTTPError('https://api.github.com', 404, 'not found', {}, None)
            if path == '/git/commits/' + BASE:
                return {'tree': {'sha': 'base-tree'}}
            if path == '/pulls':
                return {'html_url': 'https://github.com/owner/repo/pull/1'}
            return {'sha': 'created-object'}
        env = {'CHECKED_PROPOSAL_SHA': ai.fingerprint(result()), 'GITHUB_RUN_ID': '123', 'GITHUB_REPOSITORY': 'owner/repo'}
        with patch.dict(os.environ, env), patch.object(ai, 'github', side_effect=api):
            ai.draft(result(), REQUEST, ai.candidate(result(), REQUEST))
        writes = [(path, data) for path, data in calls if data is not None]
        self.assertEqual([path for path, _ in writes], ['/git/blobs', '/git/trees', '/git/commits', '/git/refs', '/pulls'])
        tree = next(data for path, data in writes if path == '/git/trees')
        self.assertEqual([item['path'] for item in tree['tree']], [CHAPTER])
        self.assertEqual(writes[-2][1]['ref'], 'refs/heads/continuous-ai/123')
        self.assertTrue(writes[-1][1]['draft'])
        self.assertEqual(writes[-1][1]['base'], 'main')
        self.assertIn('checked this base + proposal fingerprint before PR creation', writes[-1][1]['body'])
        self.assertIn('Check the current PR head SHA', writes[-1][1]['body'])


if __name__ == '__main__':
    unittest.main()
