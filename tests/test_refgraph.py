import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools'
sys.path.insert(0, str(TOOLS))
# The trial conversion of the current book runs only on request (npm run restructure:check):
# it is a check for the transition, not a condition on every edit of main.
CONVERT = os.environ.get('REFS_CONVERT') == '1'
ALIASES = ROOT / 'docs' / 'page-aliases.json'


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f'{name}.py')
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


rg = load('refgraph')
rs = load('restructure')

# A three-chapter book and a renumbering with the same shape as the real one:
# appendix B becomes chapter 8, old 8 and 9 move to 12 and 13, a new 9 appears.
MAP = {'state': 'planned', 'chapters': [
    {'slug': 'intro', 'from': 'ch01-intro.html', 'to': 'ch01-intro.html', 'old': '1', 'new': '1'},
    {'slug': 'regions', 'from': 'apC-regions.html', 'to': 'ch08-regions.html', 'old': 'B', 'new': '8'},
    {'slug': 'loops', 'to': 'ch09-loops.html', 'new': '9', 'status': 'new'},
    {'slug': 'tiles', 'from': 'ch08-tiles.html', 'to': 'ch12-tiles.html', 'old': '8', 'new': '12'},
    {'slug': 'async', 'from': 'ch09-async.html', 'to': 'ch13-async.html', 'old': '9', 'new': '13'},
], 'labels': {'B.x': '8.x', '8.x': '12.x', '9.x': '13.x'}}


def page(h1, body):
    return f'<html><head><title>{h1} · 책</title></head><body><article><h1>{h1}</h1>{body}</article></body></html>'


def box(kind, label, title='x'):
    return f'<div class="def"><span class="head">{kind} {label} ({title})</span><p>본문.</p></div>'


BOOK = {
    'ch01-intro.html': page('1장. 시작', (
        '<h2 id="start"><span class="sec">1.1</span>처음</h2>'
        '<p>부록 B와 8장을 차례로 본다. 정의 8.1, 8.2와 B.1절, 그리고 9장의 정의 9.1을 쓴다.</p>'
        '<p>교과서로는 Aho 외의 8.1절, Cooper·Torczon 3판 9장을 보라. 이전 판 8장도 있다.</p>'
        '<p><a href="ch08-tiles.html#tasks">8.1절</a>과 <a href="apC-regions.html">부록 B</a>를 읽는다.</p>'
        '<table><thead><tr><th>주제</th><th>장</th></tr></thead>'
        '<tbody><tr><td>타일</td><td>8, 9</td></tr><tr><td>영역</td><td>1, 부록 B</td></tr></tbody></table>')),
    'ch08-tiles.html': page('8장. 타일', (
        '<h2 id="tasks"><span class="sec">8.1</span>작업</h2>' + box('정의', '8.1') + box('정의', '8.2')
        + '<p>정의 8.1–8.2는 9.1절에서 다시 쓴다. 표 8.1을 보라.</p>'
        '<table><caption>표 8.1 작업</caption><tr><td>L</td></tr></table>')),
    'ch09-async.html': page('9장. 비동기', (
        '<h2 id="jitter"><span class="sec">9.1</span>흔들림</h2>' + box('정의', '9.1')
        + '<p>8장의 정의 8.2와 부록 B의 B.1절을 쓴다.</p>')),
    'apC-regions.html': page('부록 B. 영역', (
        '<h2 id="blocks"><span class="sec">B.1</span>블록</h2>' + box('예제', 'B.1')
        + '<p>이 부록은 8장과 9장을 이어받는다. 예제 B.1은 정의 8.1을 쓴다.</p>')),
}


class Extraction(unittest.TestCase):
    def graph(self, pages=BOOK, renumber=MAP, exclusions=()):
        return rg.Graph(pages, renumber, list(exclusions))

    def mentions(self, html):
        g = self.graph({'ch01-intro.html': page('1장. 시작', html)}, None)
        return [(m.kind, m.text, [c + ('.' + l if l else '') + s for c, l, s in m.items])
                for m in g.mentions if m.kind != 'link']

    def test_targets_cover_chapters_sections_boxes_and_captions(self):
        g = self.graph()
        labels = sorted((t.page, t.kind, t.label) for t in g.targets)
        self.assertIn(('apC-regions.html', 'chapter', 'B'), labels)
        self.assertIn(('apC-regions.html', '예제', 'B.1'), labels)
        self.assertIn(('ch08-tiles.html', '표', '8.1'), labels)
        self.assertIn(('ch08-tiles.html', 'section', '8.1'), labels)
        self.assertEqual(g.problems(), [])

    def test_lists_ranges_and_neighbouring_kinds(self):
        got = self.mentions('<p>(정의 2.2, 2.3) 표 1.1, 2.5절, 그림 10.2, 4장의 그림. 8–11장, 3.1, 3.4절, '
                            '성질 5.5(나), 1 → 2 → 6장, 예제 3.5–3.7, 부록 A의 A.2절</p>')
        self.assertIn(('정의', '정의 2.2, 2.3', ['2.2', '2.3']), got)
        self.assertIn(('표', '표 1.1', ['1.1']), got)
        self.assertIn(('section', '2.5절', ['2.5']), got)
        self.assertIn(('그림', '그림 10.2', ['10.2']), got)
        self.assertIn(('chapter', '4장', ['4']), got)
        self.assertIn(('chapter', '8–11장', ['8', '11']), got)
        self.assertIn(('section', '3.1, 3.4절', ['3.1', '3.4']), got)
        self.assertIn(('성질', '성질 5.5(나)', ['5.5(나)']), got)
        self.assertIn(('chapter', '1 → 2 → 6장', ['1', '2', '6']), got)
        self.assertIn(('예제', '예제 3.5–3.7', ['3.5', '3.7']), got)
        self.assertIn(('chapter', '부록 A', ['A']), got)
        self.assertIn(('section', 'A.2절', ['A.2']), got)

    def test_table_columns_named_chapter_hold_bare_numbers(self):
        g = self.graph()
        col = [m for m in g.mentions if m.page == 'ch01-intro.html' and m.column == '장']
        self.assertEqual([m.text for m in col], ['8', '9', '1', '부록 B'])
        self.assertEqual(col[1].keys, [('async', 'chapter', '')])

    def test_external_numbers_by_rule_and_by_exclusion(self):
        g = self.graph()
        ext = {m.text: m.external for m in g.external()}
        self.assertEqual(ext, {'8.1절': 'et-al', '9장': 'book-edition', '8장': 'previous-edition'})
        internal = [m.text for m in g.internal() if m.page == 'ch01-intro.html' and m.kind == 'chapter']
        self.assertIn('부록 B', internal)
        text = '<p>MVE 7장. Hennessy·Patterson의 3장과 부록 H. Fisher의 책은 2장이 개관이다.</p>'
        g = self.graph({'ch01-intro.html': page('1장. 시작', text)}, None,
                       [{'page': 'ch01-intro.html', 'text': '2장이 개관'}])
        self.assertEqual({m.text: m.external for m in g.mentions},
                         {'1장': '', '7장': '', '3장': 'author', '부록 H': 'list:author', '2장': 'exclusion'})

    def test_check_reports_broken_and_stale(self):
        pages = dict(BOOK)
        pages['ch01-intro.html'] = pages['ch01-intro.html'].replace('정의 8.1, 8.2', '정의 8.1, 8.7')
        g = self.graph(pages, MAP, [{'page': 'ch01-intro.html', 'text': '없는 문장 3장'},
                                    {'page': 'ch01-intro.html', 'text': '차례로 본다'}])
        probs = '\n'.join(g.problems())
        self.assertIn('no 정의 8.7', probs)
        self.assertIn("'없는 문장 3장' matches no mention (is not in the page text)", probs)
        self.assertIn("'차례로 본다' matches no mention (covers no number)", probs)
        hints = '\n'.join(rg.advice(g.problems()))
        self.assertIn('docs/renumber-exclusions.json의 조각이다. 본문을 고쳤다면 조각을 함께 고쳐라', hints)

    def test_exclusion_fragment_must_name_one_place(self):
        # A fragment marks every place it occurs. Shortened to a few words, it can also match a sentence
        # written later on the same page and turn that sentence's chapter number external without a word.
        once = BOOK['ch01-intro.html'].replace('</article>', '<p>Fisher의 책은 개관, 8장이 길다.</p></article>')
        twice = once.replace('</article>', '<p>타일 파이프라인의 개관, 8장에서 이어 간다.</p></article>')
        short, long = [{'page': 'ch01-intro.html', 'text': '개관, 8장'}], [{'page': 'ch01-intro.html', 'text': '책은 개관, 8장'}]
        g = self.graph(dict(BOOK, **{'ch01-intro.html': once}), MAP, short)
        self.assertEqual(g.problems(), [])
        self.assertEqual([m.external for m in g.mentions if 'Fisher의 책은 개관' in m.before], ['exclusion'])
        probs = self.graph(dict(BOOK, **{'ch01-intro.html': twice}), MAP, short).problems()
        self.assertEqual(probs, ["ch01-intro.html: exclusion '개관, 8장' matches 2 places on the page; "
                                 "lengthen it so it names one place"])
        self.assertIn('앞뒤 낱말로 늘려 쪽 안에서 한 곳에만 나오게 하라', '\n'.join(rg.advice(probs)))
        self.assertEqual(rs.convert(dict(BOOK, **{'ch01-intro.html': twice}), MAP, short)[-1], probs)  # conversion stops too
        # Lengthened to one place, the new sentence's 8장 is this book's chapter 8 again and is renumbered.
        g = self.graph(dict(BOOK, **{'ch01-intro.html': twice}), MAP, long)
        self.assertEqual(g.problems(), [])
        self.assertEqual([m.external for m in g.mentions if '파이프라인의 개관' in m.before], [''])
        _, _, _, out, _, _, converted = rs.convert(dict(BOOK, **{'ch01-intro.html': twice}), MAP, long)
        self.assertEqual(converted, [])
        self.assertIn('Fisher의 책은 개관, 8장이 길다.', out['ch01-intro.html'])
        self.assertIn('타일 파이프라인의 개관, 12장에서 이어 간다.', out['ch01-intro.html'])

    def test_link_text_must_match_link_target(self):
        pages = dict(BOOK)
        pages['ch01-intro.html'] = pages['ch01-intro.html'].replace('#tasks">8.1절', '#tasks">9.1절')
        self.assertIn('the link goes to', '\n'.join(self.graph(pages).problems()))

    def test_new_chapter_files_wait_for_the_transition(self):
        # one numbering per tree: a new chapter written before the renumbering is an error
        pages = dict(BOOK, **{'ch09-loops.html': page('9장. 루프', '<h2 id="u"><span class="sec">9.1</span>펼치기</h2>')})
        probs = self.graph(pages).problems()
        self.assertIn('ch09-loops.html: new chapter file exists before the renumbering', '\n'.join(probs))
        self.assertIn('전환 커밋 위의 통합 브랜치', '\n'.join(rg.advice(probs)))


class Conversion(unittest.TestCase):
    def convert(self, pages=BOOK, exclusions=()):
        return rs.convert(pages, MAP, list(exclusions))

    def test_simultaneous_substitution_renames_and_particles(self):
        plan, before, edits, out, _, after, probs = self.convert()
        self.assertEqual(probs, [])
        self.assertEqual(sorted(out), ['ch01-intro.html', 'ch08-regions.html', 'ch12-tiles.html', 'ch13-async.html'])
        intro = out['ch01-intro.html']
        # B→8 and 8→12 in one pass: the new 8 is not read again as the old 8
        self.assertIn('8장과 12장을 차례로 본다. 정의 12.1, 12.2와 8.1절, 그리고 13장의 정의 13.1을 쓴다.', intro)
        self.assertIn('Aho 외의 8.1절, Cooper·Torczon 3판 9장을 보라. 이전 판 8장도 있다.', intro)
        self.assertIn('<a href="ch12-tiles.html#tasks">12.1절</a>과 <a href="ch08-regions.html">8장</a>을 읽는다.', intro)
        self.assertIn('<td>12, 13</td>', intro)
        self.assertIn('<td>1, 8</td>', intro)
        regions = out['ch08-regions.html']
        self.assertIn('<title>8장. 영역 · 책</title>', regions)
        self.assertIn('<h1>8장. 영역</h1>', regions)
        self.assertIn('<span class="sec">8.1</span>', regions)
        self.assertIn('예제 8.1 (x)', regions)
        self.assertIn('이 부록은 12장과 13장을 이어받는다. 예제 8.1은 정의 12.1을 쓴다.', regions)
        self.assertIn('정의 12.1–12.2는 13.1절에서 다시 쓴다. 표 12.1을 보라.', out['ch12-tiles.html'])
        self.assertIn('12장의 정의 12.2와 8장의 8.1절을 쓴다.', out['ch13-async.html'])

    def test_new_chapters_use_the_new_numbers_after_the_transition(self):
        # the integration branch: the transition commit, then a new chapter written in the new numbering
        _, _, _, out, excl, _, probs = self.convert()
        self.assertEqual(probs, [])
        pages = dict(out, **{'ch09-loops.html': page('9장. 루프', (
            '<h2 id="u"><span class="sec">9.1</span>펼치기</h2>' + box('정의', '9.1')
            + '<p>정의 9.1은 8장의 예제 8.1을 넓힌다. 12장의 정의 12.2와 13.1절, '
              '<a href="ch12-tiles.html#tasks">12.1절</a>도 쓴다.</p>'))})
        g = rg.Graph(pages, MAP, excl)
        self.assertEqual((g.state, g.problems()), ('post', []))
        loops = {m.text: m.keys for m in g.mentions if m.page == 'ch09-loops.html'}
        self.assertEqual(loops['정의 9.1'], [('loops', '정의', '1')])
        self.assertEqual(loops['예제 8.1'], [('regions', '예제', '1')])
        self.assertEqual(loops['정의 12.2'], [('tiles', '정의', '2')])
        self.assertEqual(loops['13.1절'], [('async', 'section', '1')])

    def test_correspondence_check_catches_a_wrong_number(self):
        plan, before, edits, out, excl, after, probs = self.convert()
        broken = dict(out)
        broken['ch13-async.html'] = broken['ch13-async.html'].replace('정의 12.2', '정의 12.1')
        after = rg.Graph(broken, MAP, excl)
        self.assertTrue(any('pointed at' in p for p in rs.compare(before, after, plan)))
        broken = dict(out)
        broken['ch01-intro.html'] = broken['ch01-intro.html'].replace('이전 판 8장', '이전 판 12장')
        after = rg.Graph(broken, MAP, excl)
        self.assertTrue(any('external number changed' in p for p in rs.compare(before, after, plan)))

    def test_manual_list_names_what_numbers_cannot_fix(self):
        import tempfile
        pages = dict(BOOK)
        pages['ch09-async.html'] = pages['ch09-async.html'].replace('</article>', '<p>1–9장의 도구.</p></article>')
        pages['ch08-tiles.html'] = pages['ch08-tiles.html'].replace('</article>', '<p>1장까지의 단위는 연산이었다.</p></article>')
        plan, before, edits, out, _, after, probs = self.convert(pages)
        with tempfile.TemporaryDirectory() as root:
            man = rs.manual_items(before, after, plan, edits, root)
        self.assertTrue(any('apC-regions.html' in x and '이 부록' in x for x in man['relative']))
        self.assertTrue(any('ch08-regions.html → ch12-tiles.html' in x for x in man['direction']))
        self.assertTrue(any('1–9장' in x and '새로 들어오는 장 8, 9' in x for x in man['ranges']))
        self.assertTrue(any('1장⟩까지' in x and '앞 장이 9장' in x for x in man['ranges']))
        self.assertTrue(any('부록 B' in x and '조사 와 → 과' in x for x in man['kind']))

    def test_map_must_be_one_to_one(self):
        bad = dict(MAP, chapters=MAP['chapters'] + [{'slug': 'x', 'from': 'ch02-x.html', 'to': 'ch02-x.html',
                                                    'old': '2', 'new': '12'}])
        self.assertTrue(rs.Plan(bad).problems)
        twice = dict(MAP, chapters=MAP['chapters'] + [{'slug': 'tiles', 'to': 'ch02-x.html', 'new': '2'}])
        self.assertIn('two chapters share a slug', rs.Plan(twice).problems)
        lacking = dict(MAP, chapters=[{'slug': 'x', 'from': 'ch02-x.html', 'to': 'ch02-y.html'}])
        self.assertEqual(rs.Plan(lacking).problems, ['chapters[0] has no new, old'])

    def test_overlapping_edits_are_refused(self):
        ed = rs.Edits()
        ed.add('p.html', 0, 3, 'x', 'mention', '')
        ed.add('p.html', 2, 4, 'y', 'mention', '')
        with self.assertRaisesRegex(ValueError, 'overlapping edits'):
            ed.apply({'p.html': 'abcdef'})
        ed = rs.Edits()
        ed.add('p.html', 2, 4, 'y', 'mention', '')
        ed.add('p.html', 0, 2, 'x', 'mention', '')
        self.assertEqual(ed.apply({'p.html': 'abcdef'}), {'p.html': 'xyef'})


COURSE_JS = '''(function () {
  var CHAPTERS = [
    { part: "시작", items: [["ch01-intro.html", "1", "시작"]] },
    { part: "가속기", items: [
      ["ch08-tiles.html", "8", "타일"],
      ["ch09-async.html", "9", "비동기"]] },
    { part: "부록", items: [["apC-regions.html", "B", "영역"]] },
    { part: "이전 판", collapsed: true, items: [["08-tiles.html", "8", "타일"]] }
  ];
  VL.CHAPTERS = CHAPTERS;
})();
'''


class Run(unittest.TestCase):
    """restructure.main on a small project in a temporary folder."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, src in BOOK.items():
            self.write(f'course/{name}', src)
        self.write('course/08-tiles.html', page('8장. 이전 판', '<p>옛 본문.</p>'))
        self.write('course/assets/course.js', COURSE_JS)
        self.write('course/assets/refs.js', 'var REFS = { a: { note: "다른 책 3장, 이 책 9장의 정의." } };\n')
        self.write('docs/renumber-map.json', json.dumps(MAP, ensure_ascii=False, indent=2) + '\n')
        self.write('docs/renumber-exclusions.json', '{"exclusions": []}\n')

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rs.main(['--root', str(self.root), '--no-git', *args])
        return code, out.getvalue()

    def test_applies_once_and_refuses_to_run_again(self):
        code, out = self.run_main('--dry-run', '--report', str(self.root / 'build' / 'report.md'))
        self.assertEqual(code, 0, out)
        report = (self.root / 'build' / 'report.md').read_text(encoding='utf-8')
        self.assertIn('course/assets/refs.js:1: \'9장\'', report)   # this book's 9장, or another book's?
        self.assertNotIn('refs.js:1: \'3장\'', report)
        self.assertIn('새 장 항목 더하기: ["ch09-loops.html", "9", ""]', report)
        self.assertEqual(self.run_main()[0], 0)
        course = self.root / 'course'
        self.assertEqual(sorted(p.name for p in course.glob('*.html')),
                         ['08-tiles.html', 'ch01-intro.html', 'ch08-regions.html', 'ch12-tiles.html', 'ch13-async.html'])
        js = (course / 'assets' / 'course.js').read_text(encoding='utf-8')
        self.assertEqual(js, COURSE_JS.replace('"ch08-tiles.html", "8"', '"ch12-tiles.html", "12"')
                         .replace('"ch09-async.html", "9"', '"ch13-async.html", "13"')
                         .replace('"apC-regions.html", "B"', '"ch08-regions.html", "8"'))
        renumber = json.loads((self.root / 'docs' / 'renumber-map.json').read_text(encoding='utf-8'))
        self.assertEqual(renumber['state'], 'applied')
        g = rg.Graph(rg.read_pages(str(course)), renumber, [])
        self.assertEqual((g.state, g.problems()), ('post', []))
        # a second run, and a run after the map's state is put back, both stop before writing
        code, out = self.run_main()
        self.assertEqual((code, out.strip()), (2, 'the renumber map is already applied'))
        path = self.root / 'docs' / 'renumber-map.json'
        path.write_text(path.read_text(encoding='utf-8').replace('"state": "applied"', '"state": "planned"'),
                        encoding='utf-8')
        code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn('the tree is not in the old numbering', out)
        self.assertEqual(sorted(p.name for p in course.glob('ch*.html')),
                         ['ch01-intro.html', 'ch08-regions.html', 'ch12-tiles.html', 'ch13-async.html'])

    def test_chapters_label_must_match_the_map(self):
        self.write('course/assets/course.js', COURSE_JS.replace('"ch09-async.html", "9"', '"ch09-async.html", "7"'))
        code, out = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("CHAPTERS labels ch09-async.html '7', the map says '9'", out)
        self.assertTrue((self.root / 'course' / 'ch09-async.html').exists())

    def test_chapters_check_catches_any_other_change(self):
        plan = rs.Plan(MAP)
        js = rs.ChaptersJs(str(self.root), plan)
        self.assertEqual((len(js.edits), js.problems), (6, []))
        for broken in (js.after.replace('"타일"]', '"타일 "]'), js.after.replace('VL.CHAPTERS', 'VL.LIST'),
                       js.after.replace('"ch13-async.html", "13"', '"ch13-async.html", "9"'),
                       js.after.replace('"13"', '13')):   # not data that course/tools/chapters.py reads
            js.after = broken
            self.assertTrue(js.check(plan), broken)

    def test_chapters_are_read_by_course_tools_chapters(self):
        plan = rs.Plan(MAP)
        quoted = COURSE_JS.replace('part:', '"part":').replace('items:', '"items":')
        self.write('course/assets/course.js', quoted)
        js = rs.ChaptersJs(str(self.root), plan)
        self.assertEqual(js.problems, [])
        self.assertIn('{ "part": "가속기", "items": [\n      ["ch12-tiles.html", "12", "타일"]', js.after)
        # what chapters.py refuses, the conversion refuses before writing anything
        for text in (COURSE_JS.replace('"영역"]]', '"영역"],]'), COURSE_JS.replace(' },\n', ' }, // 주석\n', 1),
                     COURSE_JS.replace('part: "시작",', 'part: "시작", part: "처음",')):
            self.write('course/assets/course.js', text)
            js = rs.ChaptersJs(str(self.root), plan)
            self.assertEqual((js.edits, js.after), ([], None), text)
            self.assertTrue(js.problems and js.problems[0].startswith('course.js: '), js.problems)

    def test_new_suspect_in_a_renumbered_chapter_stops_the_run(self):
        intro = self.root / 'course' / 'ch01-intro.html'
        intro.write_text(intro.read_text(encoding='utf-8').replace(
            '</article>', '<p>Aho 등의 8.1절과 Aho 등의 1.1절도 같다.</p></article>'), encoding='utf-8')
        code, out = self.run_main('--dry-run', '--report', str(self.root / 'build' / 'report.md'))
        self.assertEqual(code, 1)
        self.assertIn("new suspect '8.1절'", out)
        self.assertNotIn("new suspect '1.1절'", out)   # chapter 1 keeps its number
        self.assertEqual(self.run_main()[0], 1)
        self.assertTrue(intro.exists())
        self.assertEqual(self.run_main('--update-suspects')[0], 0)
        saved = json.loads((self.root / 'docs' / 'renumber-suspects.json').read_text(encoding='utf-8'))
        self.assertEqual([s['text'] for s in saved['suspects']], ['8.1절', '1.1절'])
        self.assertEqual(self.run_main('--dry-run')[0], 0)


class Manuscript(unittest.TestCase):
    def test_current_book_has_no_broken_references(self):
        g = rg.Graph(rg.read_pages(), rg.load_map(), rg.load_exclusions())
        probs = g.problems()
        self.assertEqual(probs, [], '\n'.join(['참조 검사 실패. python3 course/tests/check_refs.py로 다시 본다.']
                                              + rg.advice(probs)))
        self.assertGreaterEqual(len([t for t in g.targets if t.kind not in ('chapter', 'section')]), 399)

    def test_a_shortened_exclusion_cannot_hide_a_new_sentence_on_its_page(self):
        # A fragment such as '개관, 8장' (ch01) also matches a new sentence that repeats it, whose 8장 is this
        # book's chapter 8. Without the one-place rule the check passed and the renumbering left that 8장 as a
        # wrong number. The fragment is taken from the list, so editing its sentence together with the fragment
        # (what the check asks for) keeps this test passing.
        pages, exclusions = rg.read_pages(), rg.load_exclusions()
        ex = exclusions[0]
        head, tail = pages[ex['page']].rsplit('</article>', 1)
        pages[ex['page']] = head + f'<p>새로 쓴 문장: {ex["text"]}</p>\n</article>' + tail
        probs = rg.Graph(pages, rg.load_map(), exclusions).problems()
        self.assertEqual(probs, [f"{ex['page']}: exclusion '{ex['text']}' matches 2 places on the page; "
                                 "lengthen it so it names one place"])

    @unittest.skipUnless(CONVERT, 'trial conversion runs with REFS_CONVERT=1 (npm run restructure:check)')
    def test_renumber_map_converts_the_current_book_cleanly(self):
        renumber = rg.load_map()
        pages, exclusions = rg.read_pages(), rg.load_exclusions()
        if renumber.get('state') == 'applied':
            # after the conversion the book is in the new numbering and nothing is left to convert
            self.assertEqual(rg.Graph(pages, renumber, exclusions).state, 'post')
            return
        plan, before, *_, probs = rs.convert(pages, renumber, exclusions)
        self.assertEqual(probs, [])
        self.assertEqual(rs.ChaptersJs(str(ROOT), plan).problems, [])
        _, risky = rs.suspect_rows(before, plan, rs.load_suspects(str(ROOT / 'docs' / 'renumber-suspects.json')))
        self.assertEqual([f'{m.page}:{m.line} {m.text}' for m in risky], [], rs.SUSPECT_HOW)

    @unittest.skipUnless(ALIASES.exists(), 'docs/page-aliases.json is not on this branch')
    def test_page_aliases_match_the_renumber_map(self):
        aliases = {(a['from'], a['to']) for a in json.loads(ALIASES.read_text(encoding='utf-8'))['aliases']}
        renames = {(e['from'], e['to']) for e in rg.load_map()['chapters'] if e.get('from') and e['from'] != e['to']}
        self.assertEqual(aliases, renames, 'docs/page-aliases.json and docs/renumber-map.json name different renames')


if __name__ == '__main__':
    unittest.main()
