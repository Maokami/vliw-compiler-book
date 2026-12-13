import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RETIRED_LINKS = ('vliw-compiler-book' + '-public', 'chatgpt' + '.site', 'claude.ai/' + 'artifact')


def retired_link_paths(root):
    command = ['git', 'grep', '-IlF']
    for term in RETIRED_LINKS:
        command.extend(['-e', term])
    command.extend(['--', '.', ':!.sync/artifact-reviews'])
    result = subprocess.run(command, cwd=root, capture_output=True, text=True)
    if result.returncode not in (0, 1):
        result.check_returncode()
    return set(result.stdout.splitlines())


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
        from build_pages import intake_attributes, render
        endpoint = 'https://vliw-reader-intake.almost97sloth.workers.dev/submit'
        intake = intake_attributes({'READER_INTAKE_ENDPOINT': endpoint, 'READER_INTAKE_SITEKEY': 'test'})
        page = render('ch01-ilp.html', '<head></head><article></article>', '0' * 40, intake)
        self.assertIn(f'data-intake-endpoint="{endpoint}"', page)
        site = 'https://maokami.github.io/vliw-compiler-book'
        self.assertIn(f'rel="canonical" href="{site}/course/ch01-ilp.html"', page)
        self.assertIn(f'data-site="{site}"', page)

    def test_tracked_files_have_no_retired_links(self):
        self.assertEqual(retired_link_paths(ROOT), set())

    def test_conflict_evidence_and_published_sources(self):
        with tempfile.TemporaryDirectory() as workdir:
            root = Path(workdir)
            subprocess.run(['git', 'init', '--quiet'], cwd=root, check=True)
            archive = root / '.sync/artifact-reviews' / ('f' * 64) / 'incoming.html.txt'
            archive.parent.mkdir(parents=True)
            archive.write_text('https://book.' + RETIRED_LINKS[1] + '/course/')
            subprocess.run(['git', 'add', '.'], cwd=root, check=True)
            self.assertEqual(retired_link_paths(root), set())
            files = ('README.md', 'docs/authoring.md', 'course/example.html')
            for filename, term in zip(files, RETIRED_LINKS):
                path = root / filename
                path.parent.mkdir(exist_ok=True)
                path.write_text(term)
            subprocess.run(['git', 'add', '.'], cwd=root, check=True)
            self.assertEqual(retired_link_paths(root), set(files))

    def test_deploy_job_requires_a_checked_source_and_pages_credentials(self):
        workflow = (ROOT / '.github/workflows/publish-pages.yml').read_text()
        parsed = subprocess.check_output(
            [ROOT / 'node_modules/.bin/yaml', '--single', '--strict', '--json'],
            cwd=ROOT, input=workflow, text=True,
        )
        deploy = json.loads(parsed)['jobs']['deploy']
        self.assertEqual(deploy['needs'], 'build')
        self.assertEqual(deploy['if'], "needs.build.outputs.source != ''")
        self.assertEqual(deploy['environment']['name'], 'github-pages')
        self.assertEqual(deploy['permissions'], {'pages': 'write', 'id-token': 'write'})

    def test_issue_template_matches_the_managed_correction_form(self):
        self.assertEqual((ROOT / '.github/ISSUE_TEMPLATE/correction.md').read_bytes(),
                         (ROOT / 'tools/pages/correction.md').read_bytes())
