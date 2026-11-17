import importlib.util
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))


def load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f'{name}.py')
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
        g = self.graph(pages, MAP, [{'page': 'ch01-intro.html', 'text': '없는 문장 3장'}])
        probs = '\n'.join(g.problems())
        self.assertIn('no 정의 8.7', probs)
        self.assertIn('matches no mention', probs)

    def test_link_text_must_match_link_target(self):
        pages = dict(BOOK)
        pages['ch01-intro.html'] = pages['ch01-intro.html'].replace('#tasks">8.1절', '#tasks">9.1절')
        self.assertIn('the link goes to', '\n'.join(self.graph(pages).problems()))

    def test_symbolic_references_and_new_files_use_the_new_numbers(self):
        pages = dict(BOOK)
        pages['ch01-intro.html'] = pages['ch01-intro.html'].replace(
            '</article>', '<p>{{ch:tiles}}와 정의 {{n:tiles}}.2, <a data-chref="tiles#tasks">링크</a>.</p></article>')
        pages['ch09-loops.html'] = page('9장. 루프', '<h2 id="unroll"><span class="sec">9.1</span>펼치기</h2>'
                                        + box('정의', '9.1') + '<p>정의 9.1은 {{ch:regions}}의 정의를 넓힌다. 13장과 정의 13.1.</p>')
        g = self.graph(pages)
        self.assertEqual(g.problems(), [])
        loops = {m.text: m.keys for m in g.mentions if m.page == 'ch09-loops.html'}
        self.assertEqual(loops['정의 9.1'], [('loops', '정의', '1')])
        self.assertEqual(loops['정의 13.1'], [('async', '정의', '1')])
        intro = {m.text: m.keys for m in g.mentions if m.page == 'ch01-intro.html'}
        self.assertEqual(intro['정의 9.1'], [('async', '정의', '1')])
        self.assertEqual(intro['정의 {{n:tiles}}.2'], [('tiles', '정의', '2')])
        bad = dict(pages, **{'ch01-intro.html': pages['ch01-intro.html'].replace('{{ch:tiles}}', '{{ch:nope}}')})
        self.assertIn('no chapter {{ch:nope}}', '\n'.join(self.graph(bad).problems()))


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

    def test_symbolic_references_become_numbers(self):
        pages = dict(BOOK)
        pages['ch01-intro.html'] = pages['ch01-intro.html'].replace(
            '</article>', '<p>{{ch:tiles}}를 보고 정의 {{n:tiles}}.2와 <a data-chref="tiles#tasks">작업</a>, '
                          '{{ch:loops}}를 읽는다.</p></article>')
        pages['ch09-loops.html'] = page('9장. 루프', '<h2 id="u"><span class="sec">9.1</span>펼치기</h2>'
                                        + box('정의', '9.1') + '<p>정의 9.1, {{n:regions}}.1절, 13장.</p>')
        _, _, _, out, _, _, probs = self.convert(pages)
        self.assertEqual(probs, [])
        self.assertIn('12장을 보고 정의 12.2와 <a href="ch12-tiles.html#tasks">작업</a>, 9장을 읽는다.',
                      out['ch01-intro.html'])
        self.assertIn('정의 9.1, 8.1절, 13장.', out['ch09-loops.html'])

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


class Manuscript(unittest.TestCase):
    def test_current_book_has_no_broken_references(self):
        g = rg.Graph(rg.read_pages(), rg.load_map(), rg.load_exclusions())
        self.assertEqual(g.problems(), [])
        self.assertGreaterEqual(len([t for t in g.targets if t.kind not in ('chapter', 'section')]), 399)

    def test_renumber_map_converts_the_current_book_cleanly(self):
        renumber = rg.load_map()
        pages, exclusions = rg.read_pages(), rg.load_exclusions()
        if renumber.get('state') == 'applied':
            # after the conversion the book is in the new numbering and nothing is left to convert
            self.assertEqual(rg.Graph(pages, renumber, exclusions).state, 'post')
            return
        *_, probs = rs.convert(pages, renumber, exclusions)
        self.assertEqual(probs, [])


if __name__ == '__main__':
    unittest.main()
