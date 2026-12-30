from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from build_pages import add_passages, intake_attributes, reader_location, render


class Anchors(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids = Counter()
        self.passages = {}
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if data.get("id"):
            self.ids[data["id"]] += 1
        if data.get("id") and "data-passage" in data:
            self.passages[data["id"]] = data["data-passage"]


def example(body):
    return '<article><h1>장 제목</h1><h2 id="latency">지연</h2>' + body + '</article>'


class PagesEditionTest(unittest.TestCase):
    def test_shifted_text_keeps_its_target_but_duplicates_fall_back(self):
        paragraph = '<p>곱셈 지연은 3 cycle이다.</p>'
        original = add_passages("test", example(paragraph))
        anchor, = re.findall(r'id="(passage-latency--[a-f0-9]{16})"', original)
        shifted = add_passages("test", example("<p>앞 문단을 추가한다.</p>" + paragraph))
        duplicate = add_passages("test", example(paragraph * 2))
        self.assertIn(anchor, Anchors(shifted).passages)
        self.assertNotIn(anchor, Anchors(duplicate).ids)
        self.assertEqual(duplicate.count('<p data-passage="latency">'), 2)

    def test_curated_anchor_survives_text_edit_and_widget_is_excluded(self):
        body = '<div class="example" id="worked"><p>값은 3이다.</p></div>'
        body += '<div data-widget="axpy"><p>위젯에만 있는 문구</p></div>'
        before, after = [add_passages("test", example(text)) for text in (body, body.replace("3", "4"))]
        self.assertEqual(Anchors(before).passages["worked"], "latency")
        self.assertEqual(Anchors(after).passages["worked"], "latency")
        self.assertIn('<div data-widget="axpy"><p>위젯에만 있는 문구</p></div>', after)

    def test_former_passage_requires_a_unique_target(self):
        alias = 'passage-latency--' + '0' * 16
        body = f'<p id="fixed" data-former-passage="{alias}">지연은 3이다.</p>'
        self.assertIn(f'data-former-passage="{alias}"', add_passages("test", example(body)))
        with self.assertRaisesRegex(ValueError, "must be unique"):
            add_passages("test", example(body + body.replace('id="fixed"', 'id="second"')))
        with self.assertRaisesRegex(ValueError, "invalid former passage"):
            add_passages("test", example(body.replace('id="fixed"', '')))

    def test_all_numbered_chapters_and_appendices_have_valid_targets(self):
        chapters = sorted((ROOT / "course").glob("ch[0-9][0-9]-*.html"))
        chapters += [ROOT / "course" / name for name in ("apA-walkthrough.html", "apB-hexagon.html")]
        self.assertEqual(len(chapters), 17)
        for path in chapters:
            with self.subTest(path=path.name):
                original = path.read_text()
                output = render(path.name, original, "0" * 40)
                self.assertIn('src="assets/reader.js"', output)
                self.assertIn('href="#chapter-discussion"', output)
                self.assertIn('href="#saved-passages"', output)
                anchors = Anchors(output)
                new = anchors.ids.keys() - Anchors(original).ids.keys()
                self.assertTrue(all(anchors.ids[key] == 1 for key in new))
                self.assertTrue(all(section in anchors.ids for section in anchors.passages.values()))
                self.assertGreater(len(anchors.passages), 30)
                location = reader_location(path.name, output, "0" * 40)
                self.assertIn("hexagon-lab" if path.name == "apB-hexagon.html" else "chapter-start", location["anchors"])
                self.assertEqual(set(location["anchors"]), anchors.passages.keys() | set(anchors.passages.values()))

    def test_configured_chapter_exposes_review_controls_and_public_location(self):
        endpoint = "https://vliw-reader-intake.almost97sloth.workers.dev/submit"
        settings = {"READER_INTAKE_ENDPOINT": endpoint, "READER_INTAKE_SITEKEY": "site_test"}
        source = (ROOT / "course" / "ch01-ilp.html").read_text()
        revision = "a" * 40
        output = render("ch01-ilp.html", source, revision, intake_attributes(settings))
        self.assertIn(f'data-intake-endpoint="{endpoint}"', output)
        self.assertIn('data-intake-sitekey="site_test"', output)
        self.assertIn('data-compose="question"', output)
        self.assertIn('data-compose="correction"', output)
        self.assertIn('src="assets/intake.js"', output)
        self.assertNotIn("data-intake-endpoint", render("ch01-ilp.html", source, revision))
        self.assertEqual(intake_attributes({"READER_INTAKE_ENDPOINT": endpoint}), "")
        shared_endpoint = endpoint.replace("vliw-", "pl-")
        self.assertEqual(
            intake_attributes({**settings, "READER_INTAKE_ENDPOINT": shared_endpoint}),
            f' data-intake-endpoint="{shared_endpoint}" data-intake-sitekey="site_test"',
        )
        with self.assertRaises(ValueError):
            intake_attributes({**settings, "READER_INTAKE_ENDPOINT": endpoint.replace("vliw-", "unknown-")})
        with self.assertRaises(ValueError):
            intake_attributes({**settings, "READER_INTAKE_ENDPOINT": endpoint.replace("intake.", "intake-pages.")})
        location = reader_location("ch01-ilp.html", output, revision)
        self.assertEqual(location["revision"], revision)
        self.assertEqual(set(location), {"revision", "anchors"})
        self.assertIn("chapter-start", location["anchors"])
        self.assertTrue(set(location["anchors"]) <= Anchors(output).ids.keys())
