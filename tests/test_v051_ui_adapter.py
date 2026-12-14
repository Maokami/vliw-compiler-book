"""Regression tests for textbook-template v0.5.1 (non-Lean html-split) UI & adapters."""

from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from build_pages import adapt_vliw_html, render, wrap_chapter_endmatter  # noqa: E402
from pages import polish  # noqa: E402


class TreeInspector(HTMLParser):
    """Collect element metadata along with ancestor context."""

    def __init__(self, source):
        super().__init__()
        self.stack = []
        self.tables = []
        self.details = []
        self.divs = []
        self.asides = []
        self.headers = []
        self.stylesheets = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        classes = set((data.get("class") or "").split())
        ancestors = list(self.stack)
        if tag == "link" and data.get("rel") == "stylesheet":
            self.stylesheets.append(data.get("href", ""))
        elif tag == "table":
            self.tables.append((data, classes, ancestors))
        elif tag == "details":
            self.details.append((data, classes, ancestors))
        elif tag == "div":
            self.divs.append((data, classes, ancestors))
        elif tag == "aside":
            self.asides.append((data, classes, ancestors))
        elif tag == "header":
            self.headers.append((data, classes, ancestors))
        if tag not in {"meta", "link", "br", "hr", "img", "input"}:
            self.stack.append((tag, data, classes))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def _is_excluded_table(ancestors):
    for _, attrs, cls in ancestors:
        if (
            (cls & {"widget", "reader-tools", "study"})
            or "data-widget" in attrs
            or "data-reservation-demo" in attrs
        ):
            return True
    return False


class NonLeanIsolationTest(unittest.TestCase):
    def test_polish_disables_lean_and_repo_has_no_lean_template_assets(self):
        self.assertIs(polish.ENABLE_LEAN, False)
        for forbidden in (
            ".devcontainer",
            "verso",
            "tools/pages/lean_playground.py",
            "tools/pages/lean_sources_ui.py",
            "tools/pages/lean-playground.json",
            "tools/pages/lean-playground.css",
            "tools/pages/lean-playground.js",
        ):
            self.assertFalse((ROOT / forbidden).exists(), forbidden)
        css = (ROOT / "tools/pages/textbook-ui.css").read_text()
        self.assertNotIn(".lean-meta", css)
        self.assertNotIn(".lean-lab", css)


class VliwAdapterAndHierarchyTest(unittest.TestCase):
    def test_body_tables_wrapped_in_table_scroll_but_widget_tables_untouched(self):
        fixture = (
            "<!doctype html><html lang='ko'><head></head><body>"
            "<div class='layout'><aside class='sidebar'></aside>"
            "<button class='menu-btn' type='button'>☰ 목차</button>"
            "<main><article class='content book'><h1>1장. 시험</h1>"
            "<div class='tbl-wrap'><table><thead><tr><th>항목</th><th>값</th></tr></thead>"
            "<tbody><tr><td>A</td><td>1</td></tr></tbody></table></div>"
            "<div class='widget' data-widget='axpy'><table><tr><td>위젯 표</td></tr></table></div>"
            "<div data-reservation-demo='1'><table><tr><td>예약표 위젯</td></tr></table></div>"
            "</article></main></div></body></html>"
        )
        out = render("ch01-ilp.html", fixture, "0" * 40)
        tree = TreeInspector(out)
        self.assertEqual(len(tree.tables), 3)

        # Body table: gets tabular class and is wrapped inside .table-scroll
        body_attrs, body_cls, body_anc = tree.tables[0]
        self.assertIn("tabular", body_cls)
        self.assertEqual(body_anc[-1][0], "div")
        self.assertIn("table-scroll", body_anc[-1][2])

        # Widget tables: neither tabular nor wrapped in .table-scroll
        for widget_attrs, widget_cls, widget_anc in tree.tables[1:]:
            self.assertNotIn("tabular", widget_cls)
            self.assertFalse(any("table-scroll" in anc[2] for anc in widget_anc))

    def test_math_block_mapping_and_callout_exclusion(self):
        fixture = (
            "<!doctype html><html lang='ko'><head></head><body><main><article class='content book'>"
            "<h1>1장. 시험</h1>"
            "<div class='def'><span class='head'>정의 1.1</span><p>정의 본문</p></div>"
            "<div class='prop'><span class='head'>성질 1.1</span><p>정리 본문</p></div>"
            "<div class='example'><span class='head'>예제 1.1</span><p>예제 본문</p></div>"
            "<div class='callout def'><p>레거시 콜아웃</p></div>"
            "</article></main></body></html>"
        )
        out = adapt_vliw_html("ch01-ilp.html", fixture, is_chapter=True)
        tree = TreeInspector(out)
        by_cls = [cls for _, cls, _ in tree.divs]
        self.assertIn({"def", "math-block", "math-block--definition"}, by_cls)
        self.assertIn({"prop", "math-block", "math-block--theorem"}, by_cls)
        self.assertIn({"example", "math-block", "math-block--example"}, by_cls)
        self.assertIn({"callout", "def"}, by_cls)

    def test_all_chapters_and_appendices_rendered_with_v051_ui(self):
        chapters = sorted((ROOT / "course").glob("ch[0-9][0-9]-*.html"))
        appendices = [ROOT / "course" / n for n in ("apA-walkthrough.html", "apB-hexagon.html")]
        all_pages = chapters + appendices
        self.assertEqual(len(all_pages), 17)

        for path in all_pages:
            with self.subTest(page=path.name):
                out = render(path.name, path.read_text(), "a" * 40)
                tree = TreeInspector(out)

                # Stylesheets load textbook-ui.css before reader.css
                self.assertIn("assets/textbook-ui.css", tree.stylesheets)
                self.assertIn("assets/reader.css", tree.stylesheets)
                self.assertLess(
                    tree.stylesheets.index("assets/textbook-ui.css"),
                    tree.stylesheets.index("assets/reader.css"),
                )

                # Single-row header present
                self.assertEqual(len(tree.headers), 1)
                self.assertIn("book-header", tree.headers[0][1])

                # Chapter guide present with standard Korean 3-line labels
                guides = [a for a in tree.asides if "chapter-guide" in a[1]]
                self.assertEqual(len(guides), 1)
                guide_html = re.search(r'<aside\b[^>]*chapter-guide[^>]*>.*?</aside>', out, re.S).group(0)
                for label in ("<strong>이 장에서.</strong>", "<strong>선수 지식.</strong>", "<strong>이어지는 내용.</strong>"):
                    self.assertIn(label, guide_html)

                # Tier 4 reader feedback .study card preserved
                studies = [a for a in tree.asides if "study" in a[1] and a[0].get("id") == "reader-tools"]
                self.assertEqual(len(studies), 1)

                # Body tables are wrapped in .table-scroll and have .tabular; widget/study tables stay untouched
                for _, t_cls, t_anc in tree.tables:
                    if _is_excluded_table(t_anc):
                        self.assertNotIn("tabular", t_cls)
                        self.assertFalse(any("table-scroll" in anc[2] for anc in t_anc))
                    else:
                        self.assertIn("tabular", t_cls)
                        self.assertTrue(any("table-scroll" in anc[2] for anc in t_anc))

                # Tier 3 endmatter: exercises open by default, solutions/notes/references/formal collapsed
                appendices_by_kind = {
                    attrs.get("data-kind"): ("open" in attrs)
                    for attrs, cls, _ in tree.details
                    if "chapter-appendix" in cls
                }
                if path.name != "apB-hexagon.html":
                    self.assertIs(appendices_by_kind.get("exercises"), True)
                if path.name.startswith("ch"):
                    self.assertIs(appendices_by_kind.get("solutions"), False)
                    self.assertIs(appendices_by_kind.get("notes"), False)
                    self.assertIs(appendices_by_kind.get("references"), False)
                    self.assertIs(appendices_by_kind.get("formal"), False)

                    # All 3 math-block tiers present in numbered chapters
                    div_classes = [cls for _, cls, _ in tree.divs]
                    self.assertTrue(any("math-block--definition" in c for c in div_classes))
                    self.assertTrue(any("math-block--theorem" in c for c in div_classes))
                    self.assertTrue(any("math-block--example" in c for c in div_classes))

                # Tier 2 inline answer disclosures inside exercises are collapsed by default
                ex_details = [
                    attrs
                    for attrs, cls, anc in tree.details
                    if "reading-detail" in cls
                    and any(a[0] == "details" and a[1].get("data-kind") == "exercises" for a in anc)
                ]
                if path.name != "apB-hexagon.html":
                    self.assertGreater(len(ex_details), 0)
                    self.assertTrue(all("open" not in d for d in ex_details))

                # No Lean artifacts leaked
                self.assertNotIn("lean-meta", out)
                self.assertNotIn('data-detail-kind="lean"', out)

    def test_non_chapter_pages_use_textbook_ui_and_table_scroll(self):
        for name in ("index.html", "cheatsheet.html", "glossary.html", "references.html"):
            with self.subTest(page=name):
                out = render(name, (ROOT / "course" / name).read_text(), "b" * 40)
                tree = TreeInspector(out)
                self.assertIn("assets/textbook-ui.css", tree.stylesheets)
                self.assertIn("assets/reader.css", tree.stylesheets)
                self.assertEqual(len(tree.headers), 1)
                for _, t_cls, t_anc in tree.tables:
                    if _is_excluded_table(t_anc):
                        self.assertNotIn("tabular", t_cls)
                        self.assertFalse(any("table-scroll" in anc[2] for anc in t_anc))
                    else:
                        self.assertIn("tabular", t_cls)
                        self.assertTrue(any("table-scroll" in anc[2] for anc in t_anc))
                # Non-chapter pages do not get chapter-guide or reader-tools study card
                self.assertFalse(any("study" in a[1] for a in tree.asides))


if __name__ == "__main__":
    unittest.main()
