from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from vliw_lab.io import read_json, load_machine, save_schedule, load_schedule
from vliw_lab.model import LabError, axpy, tiny_machine
from vliw_lab.schedule import compile_program
from vliw_lab.report import program_items, timeline_svg, write_report


class IOReportTests(unittest.TestCase):
    def test_duplicate_json_keys_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.json'
            path.write_text('{"starts":{"L":0,"L":1}}')
            with self.assertRaisesRegex(LabError, 'duplicate JSON'):
                read_json(path)

    def test_round_trip_schedule(self):
        p, m = axpy(3), tiny_machine()
        s = compile_program(p, m)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'nested/schedule.json'
            save_schedule(path, s)
            self.assertEqual(load_schedule(path), s)

    def test_json_machine_matches_builtin(self):
        path = Path(__file__).resolve().parents[1] / 'examples/tiny-machine.json'
        self.assertEqual(load_machine(path), tiny_machine())

    def test_svg_has_one_bar_per_operation(self):
        p, m = axpy(3), tiny_machine()
        items = program_items(p, m, compile_program(p, m))
        svg = ET.fromstring(timeline_svg(items))
        self.assertEqual(len(svg.findall('{http://www.w3.org/2000/svg}g')), len(p.ops))

    def test_html_contains_real_schedule_rows_and_escaped_title(self):
        p, m = axpy(2), tiny_machine()
        items = program_items(p, m, compile_program(p, m))
        class Rows(HTMLParser):
            count = 0
            def handle_starttag(self, tag, attrs):
                if tag == 'tr':
                    self.count += 1
        with tempfile.TemporaryDirectory() as directory:
            path = write_report(Path(directory)/'report.html', '<safe>', items)
            html = path.read_text()
            parser = Rows()
            parser.feed(html)
            self.assertEqual(parser.count, len(p.ops) + 1)
            self.assertIn('&lt;safe&gt;', html)
