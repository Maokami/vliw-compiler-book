"""Tests for Curriculum v2 enrichment, TypeScript build parity, and PL vNext Pages indices."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import build_pages  # noqa: E402


class CurriculumV2AndPlatformVNextTest(unittest.TestCase):
    def test_curriculum_and_style_guide_v2_docs_exist(self):
        for rel in ("docs/curriculum-v2.ko.md", "docs/style-guide-v2.ko.md"):
            doc = ROOT / rel
            self.assertTrue(doc.is_file(), rel)
            self.assertGreater(len(doc.read_text(encoding="utf-8")), 1500, rel)

    def test_home_and_all_chapters_have_curriculum_v2_elements(self):
        index_html = (ROOT / "course" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="contract-matrix"', index_html)
        self.assertIn('class="reading-routes"', index_html)
        self.assertIn('id="pdf-downloads"', index_html)

        pages = sorted((ROOT / "course").glob("ch[0-9][0-9]-*.html")) + [
            ROOT / "course" / "apA-walkthrough.html",
            ROOT / "course" / "apB-hexagon.html",
        ]
        self.assertEqual(len(pages), 17)
        for p in pages:
            with self.subTest(page=p.name):
                text = p.read_text(encoding="utf-8")
                self.assertIn('class="chapter-guide"', text)
                self.assertIn('class="key-terms"', text)
                self.assertIn('class="annotated-formula"', text)
                if p.name.startswith("ch"):
                    self.assertIn('class="proof-strategy"', text)

    def test_typescript_sources_match_compiled_js_byte_for_byte(self):
        res = subprocess.run(
            ["node", "ts/build.ts", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)

    def test_build_pages_generates_vnext_indices_and_book_id(self):
        build_pages.main()
        pages_dir = ROOT / "build" / "pages" / "course"
        ch06 = (pages_dir / "ch06-modulo.html").read_text(encoding="utf-8")
        self.assertIn('data-book-id="vliw-compiler-book"', ch06)
        self.assertIn('src="assets/ui-next.js"', ch06)
        self.assertIn('class="term-ref"', ch06)

        glossary_idx = json.loads((pages_dir / "assets" / "glossary-index.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(glossary_idx.get("terms", {})), 40)

        xref_idx = json.loads((pages_dir / "assets" / "xref-index.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(xref_idx), 100)

        cmd_idx = json.loads((pages_dir / "assets" / "command-index.json").read_text(encoding="utf-8"))
        kinds = {entry["kind"] for entry in cmd_idx}
        self.assertEqual(kinds, {"chapter", "section", "result", "term"})


if __name__ == "__main__":
    unittest.main()
