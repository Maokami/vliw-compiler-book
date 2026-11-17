"""The sidebar list in course/assets/course.js is the one chapter list the tools read."""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chapters = load('chapters', 'course/tools/chapters.py')
ai = load('continuous_ai', 'tools/continuous_ai.py')
check_pages = load('check_pages', 'course/tests/check_pages.py')
# File names after the C-plan transition (restructure-c-plan.md, "최종 파일 대응").
C_PLAN = ['ch01-ilp', 'ch02-machine', 'ch03-contract', 'ch04-deps', 'ch05-list', 'ch06-modulo', 'ch07-registers',
          'ch08-regions', 'ch09-loops', 'ch10-clusters', 'ch11-isa', 'ch12-tiles', 'ch13-async', 'ch14-trust',
          'ch15-sota', 'apA-walkthrough', 'apB-hexagon']
C_PLAN_JS = '''(function () {
  var CHAPTERS = [
    { part: "시작", items: [["index.html", "", "차례와 읽는 법"]] },
    { part: "본문", items: [
%s] },
    { part: "이전 판", collapsed: true, items: [["01-why-vliw.html", "1", "누가 병렬성을 찾는가"]] }
  ];
})();
''' % ',\n'.join('      ["%s.html", "%s", "제목"]' % (name, int(name[2:4]) if name.startswith('ch') else name[2])
                   for name in C_PLAN)


def course_js(case, text):
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    path = Path(temp.name) / 'course.js'
    path.write_text(text)
    return str(path)


class ChapterList(unittest.TestCase):
    def test_lists_existing_current_and_previous_edition_pages(self):
        current, archived = chapters.pages(), chapters.pages(archived=True)
        self.assertEqual(current[0], 'index.html')
        for name in current + archived:
            self.assertTrue((ROOT / 'course' / name).is_file(), name)
        self.assertTrue(archived and all(re.match(r'\d{2}-', name) for name in archived))
        self.assertFalse(any(re.match(r'\d{2}-', name) for name in current))

    def test_numbered_chapters_run_from_one_and_match_their_labels(self):
        numbered = [(name, label) for name, label, _ in chapters.items() if chapters.CHAPTER.fullmatch(name)]
        self.assertEqual([name for name, _ in numbered], chapters.chapters())
        expected = list(range(1, len(numbered) + 1))
        self.assertEqual([int(name[2:4]) for name, _ in numbered], expected)
        self.assertEqual([label for _, label in numbered], [str(n) for n in expected])

    def test_every_chapter_or_appendix_file_is_listed(self):
        on_disk = {path.name for path in (ROOT / 'course').glob('*.html')
                   if re.fullmatch(r'(?:ch\d{2}|ap[A-Z])-[\w-]+\.html', path.name)}
        self.assertEqual(on_disk - set(chapters.pages()), set())

    def test_reads_the_c_plan_layout(self):
        source = course_js(self, C_PLAN_JS)
        self.assertEqual(chapters.chapters(source), [name + '.html' for name in C_PLAN[:15]])
        self.assertEqual(chapters.pages(source)[-2:], ['apA-walkthrough.html', 'apB-hexagon.html'])
        self.assertEqual(chapters.pages(source, archived=True), ['01-why-vliw.html'])

    def test_rejects_anything_but_plain_data(self):
        good = '  var CHAPTERS = [\n    { part: "p", items: [["index.html", "", "t"]] }\n  ];\n'
        self.assertEqual(chapters.pages(course_js(self, good)), ['index.html'])
        for text in ['var PAGES = [];',
                     good.replace('"p"', 'NAME'),
                     good.replace('"t"]]', '"t"],]'),
                     good.replace(' }\n', ' } // note\n'),
                     good.replace('"p",', '"p", href: "x",'),
                     good.replace(', "t"', ''),
                     good.replace('index.html', '../index.html'),
                     good.replace('"t"]]', '"t"], ["index.html", "", "u"]]')]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                chapters.groups(course_js(self, text))


class ToolsReadTheList(unittest.TestCase):
    def test_check_pages_checks_every_sidebar_page(self):
        self.assertEqual(check_pages.CHAPTER_FILES, chapters.pages() + chapters.pages(archived=True))

    def accepted(self, mode, book_pages, names):
        env = {'MODE': mode, 'BASE_SHA': 'a' * 40, 'TASK': ai.FEEDBACK_TASK if mode == 'feedback' else 'Clarify prose',
               'FEEDBACK_ISSUE': '7', 'FEEDBACK_SHA': 'f' * 64, 'FEEDBACK_EDITABLE': 'true'}
        with tempfile.TemporaryDirectory() as temp:
            for name in names:
                (Path(temp) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(temp) / name).write_text('<article class="content book"><p>문장</p></article>')
            found = set()
            with patch.object(ai, 'ROOT', Path(temp)), patch.object(ai, 'book_pages', return_value=book_pages):
                for name in names:
                    with patch.dict(os.environ, dict(env, CHAPTER=name), clear=True):
                        try:
                            ai.request_from_env()
                        except ValueError:
                            continue
                    found.add(name)
        return found

    def test_continuous_ai_edits_only_listed_numbered_chapters(self):
        listed = {'course/' + name for name in chapters.chapters()}
        names = sorted({'course/' + name for name in chapters.pages() + chapters.pages(archived=True)}
                       | {'course/ch01-unlisted.html', 'course/ch99-unlisted.html', 'course/assets/course.js',
                          'course/_template.html'})
        self.assertEqual(self.accepted('edit', ai.book_pages(), names), listed)
        self.assertEqual(self.accepted('feedback', ai.book_pages(), names), listed | {'course/index.html'})

    def test_continuous_ai_follows_the_list_after_the_c_plan_transition(self):
        source = course_js(self, C_PLAN_JS)
        book_pages = frozenset('course/' + name for name in chapters.pages(source))
        names = ['course/' + name + '.html' for name in C_PLAN] + ['course/ch08-tiles.html', 'course/index.html']
        self.assertEqual(self.accepted('edit', book_pages, names),
                         {'course/' + name + '.html' for name in C_PLAN[:15]})

    def test_page_patterns_accept_listed_pages_and_c_plan_names(self):
        build_index = load('build_index', 'course/tools/build_index.py')
        check_links = load('check_links', 'course/tools/check_links.py')
        patterns = {'build_index': build_index.PAGES, 'check_links': check_links.PAGES,
                    'artifact_sync': load('artifact_sync', 'tools/artifact_sync.py').PAGE,
                    'apply_proposals': load('apply_proposals', 'tools/apply_proposals.py').PAGE,
                    'resolve_feedback': load('resolve_feedback', 'tools/resolve_feedback.py').PAGE}
        book = [name for name in chapters.pages() if re.fullmatch(r'(?:index|ch\d{2}-.+|ap[A-Z]-.+)\.html', name)]
        for tool, pattern in patterns.items():
            for name in book + [name + '.html' for name in C_PLAN]:
                self.assertTrue(pattern.fullmatch(name), (tool, name))
            for name in chapters.pages(archived=True):
                self.assertFalse(pattern.fullmatch(name), (tool, name))
        # The directory scans find no page outside the sidebar list (e.g. a renamed page left behind).
        for tool in ('build_index', 'check_links'):
            scanned = {name for name in os.listdir(ROOT / 'course') if patterns[tool].match(name)}
            self.assertTrue(set(book) <= scanned <= set(chapters.pages()), tool)


class UnreadableList(unittest.TestCase):
    """A CHAPTERS literal the reader rejects stops only the paths that choose a page to edit."""
    BASE = 'a' * 40

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in ('tools/continuous_ai.py', 'course/tools/chapters.py', '.github/continuous-ai/schema.json'):
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, self.root / path)
        source = self.root / 'course/assets/course.js'
        source.parent.mkdir(parents=True)
        # A comment inside the literal: valid JavaScript, but not the data the reader accepts.
        source.write_text(re.sub(r'(var CHAPTERS\s*=\s*\[)', r'\1 // note', (ROOT / 'course/assets/course.js').read_text(), count=1))
        with self.assertRaises(ValueError):
            chapters.groups(str(source))
        for name in ('index.html', chapters.chapters()[0]):
            (self.root / 'course' / name).write_text('<article class="content book"><p>문장</p></article>')
        self.ai = load('continuous_ai_unreadable_list', self.root / 'tools/continuous_ai.py')  # import succeeds

    def api(self, path, data=None):
        if path == '/git/ref/heads/main': return {'object': {'sha': self.BASE}}
        if path.startswith('/pulls?'): return []
        raise AssertionError('Unexpected API path: ' + path)

    def run_command(self, command, env):
        git = MagicMock(**{'check_output.return_value': self.BASE + '\n'})
        with patch.dict(os.environ, env, clear=True), patch.object(sys, 'argv', ['continuous_ai.py', command]), \
                patch.object(self.ai, 'github', side_effect=self.api), patch.object(self.ai, 'subprocess', git), \
                patch.object(self.ai, 'outputs') as outputs:
            self.ai.main()
        return outputs

    def test_research_and_organize_import_and_run_without_the_list(self):
        for mode in ('research', 'organize'):
            with self.subTest(mode=mode):
                env = {'MODE': mode, 'BASE_SHA': self.BASE, 'TASK': 'Survey recent sources', 'CHECKED_DATE': '2026-11-17'}
                self.run_command('select-feedback', env).assert_called_once_with(feedback_ready='true')
                prepared = self.run_command('prepare', env).call_args.kwargs
                self.assertEqual((prepared['base_sha'], prepared['chapter']), (self.BASE, ''))
                result = {'schema_version': 1, 'mode': mode, 'base_sha': self.BASE, 'title': '조사',
                          'summary': '보고서만 만든다.', 'sources': [], 'edits': []}
                self.run_command('capture', dict(env, AI_RESULT=json.dumps(result)))
                out = self.root / 'build/continuous-ai'
                self.assertEqual(json.loads((out / 'request.json').read_text())['mode'], mode)
                self.assertEqual(json.loads((out / 'proposal.json').read_text()), result)
                self.assertTrue((out / 'report.md').is_file())
                self.assertEqual((out / 'pr-snapshot.json').is_file(), mode == 'organize')

    def test_edit_and_feedback_page_choices_stop(self):
        page = 'course/' + chapters.chapters()[0]
        base = {'BASE_SHA': self.BASE, 'FEEDBACK_ISSUE': '7', 'FEEDBACK_SHA': 'f' * 64, 'FEEDBACK_EDITABLE': 'true'}
        for env in [dict(base, MODE='edit', CHAPTER=page, TASK='Clarify prose'),
                    dict(base, MODE='feedback', CHAPTER=page, TASK=self.ai.FEEDBACK_TASK),
                    dict(base, MODE='feedback', CHAPTER='course/index.html', TASK=self.ai.FEEDBACK_TASK)]:
            with self.subTest(mode=env['MODE'], chapter=env['CHAPTER']):
                with patch.dict(os.environ, env, clear=True), self.assertRaisesRegex(ValueError, 'CHAPTERS'):
                    self.ai.request_from_env()
                # The command line stops before any GitHub call or git check, with its usual message.
                run = subprocess.run([sys.executable, str(self.root / 'tools/continuous_ai.py'), 'prepare'],
                                     env=dict(env, PATH=os.environ.get('PATH', '')), capture_output=True, text=True)
                self.assertEqual(run.returncode, 1)
                self.assertRegex(run.stderr, r'^Continuous AI stopped: .*CHAPTERS')
                self.assertFalse((self.root / 'build').exists())

    def test_feedback_queue_stops_before_choosing_a_page(self):
        issue = {'number': 7, 'labels': []}
        snapshot = {'id': 'x', 'page': chapters.chapters()[0], 'status': 'open', 'body': '설명이 필요합니다.', 'kind': 'comment'}
        with patch.dict(os.environ, {'MODE': 'feedback', 'BASE_SHA': self.BASE, 'FEEDBACK_ISSUE': '7'}, clear=True), \
                patch.object(self.ai, 'github', side_effect=self.api), \
                patch.object(self.ai, 'feedback_issue', return_value=(issue, snapshot, 'f' * 64)), \
                patch.object(self.ai, 'feedback_reviewed', return_value=False), \
                patch.object(self.ai, 'outputs') as outputs, self.assertRaisesRegex(ValueError, 'CHAPTERS'):
            self.ai.select_feedback()
        outputs.assert_not_called()


if __name__ == '__main__':
    unittest.main()
