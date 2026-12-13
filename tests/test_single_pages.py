import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SingleRepositoryPages(unittest.TestCase):
    def test_deployment_uses_pages_artifact(self):
        workflow = (ROOT / '.github/workflows/publish-pages.yml').read_text()
        for action in ('configure-pages', 'upload-pages-artifact', 'deploy-pages'):
            self.assertIn('actions/' + action + '@', workflow)
        self.assertNotIn('git push', workflow)
        self.assertIn("vars.PAGES_ENABLED == 'true'", workflow)

    def test_reader_urls(self):
        from sys import path
        path.insert(0, str(ROOT / 'tools'))
        from build_pages import render
        page = render('ch01-ilp.html', '<head></head><article></article>', '0' * 40)
        site = 'https://maokami.github.io/vliw-compiler-book'
        self.assertIn(f'rel="canonical" href="{site}/course/ch01-ilp.html"', page)
        self.assertIn(f'data-site="{site}"', page)

    def test_tracked_files_have_no_retired_links(self):
        for term in ('vliw-compiler-book' + '-public', 'chatgpt' + '.site', 'claude.ai/' + 'artifact'):
            result = subprocess.run(['git', 'grep', '-IlF', term], cwd=ROOT, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stdout.decode())
