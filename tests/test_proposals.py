import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('proposals', Path(__file__).resolve().parents[1] / 'tools/apply_proposals.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class ProposalsTests(unittest.TestCase):
    def test_applies_text_and_escapes_markup(self):
        source = '<article><p>결과는 3 cycle 뒤에 나온다.</p></article>'
        result = mod.replace_quote(source, '3 cycle', '<script>alert(1)</script>')
        self.assertIn('&lt;script&gt;', result)
        self.assertNotIn('<script>', result)

    def test_refuses_ambiguous_and_cross_markup_quotes(self):
        for source, quote in [('<article><p>결과 결과</p></article>', '결과'), ('<article><p>결과는 <b>3</b> cycle</p></article>', '3 cycle')]:
            with self.assertRaises(ValueError):
                mod.replace_quote(source, quote, '설명')
