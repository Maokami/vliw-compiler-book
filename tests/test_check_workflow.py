"""Policy for the textbook check and its publication handoff."""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORKFLOWS = REPO / '.github/workflows'
CHECK = WORKFLOWS / 'check.yml'


class TextbookCheckWorkflow(unittest.TestCase):
    def setUp(self):
        self.check = CHECK.read_text(encoding='utf-8')

    def test_only_main_pushes_and_all_pull_requests_trigger_checks(self):
        self.assertRegex(
            self.check,
            r'(?m)^on:\n  push:\n    branches: \[main\]\n  pull_request:\n(?=\S)',
        )

    def test_concurrency_cancels_only_preceding_runs_of_the_same_pull_request(self):
        self.assertRegex(
            self.check,
            r'(?m)^concurrency:\n(?:  #[^\n]*\n)*'
            r'  group: textbook-check-\$\{\{ github\.event_name \}\}-'
            r'\$\{\{ github\.event\.pull_request\.number \|\| github\.run_id \}\}\n'
            r"  cancel-in-progress: \$\{\{ github\.event_name == 'pull_request' \}\}$",
        )

    def test_check_job_has_stable_name_and_timeout(self):
        self.assertRegex(
            self.check,
            r'(?m)^jobs:\n  check:\n    name: Textbook check\n'
            r'    runs-on: [^\n]+\n    timeout-minutes: 20$',
        )

    def test_actions_are_pinned_in_check_and_content_publication(self):
        for path in (CHECK, WORKFLOWS / 'publish-content.yml'):
            with self.subTest(workflow=path.name):
                refs = re.findall(r'(?m)^ +(?:- )?uses: *(.*)$', path.read_text(encoding='utf-8'))
                self.assertTrue(refs, f'{path.name} must use actions')
                for ref in refs:
                    self.assertRegex(ref, r'^[\w./-]+@[0-9a-f]{40} +# v[0-9.]+$')

    def test_pages_publication_matches_check_workflow(self):
        self.assertRegex(self.check, r'(?m)^name: Check textbook$')
        check_name = self.check.splitlines()[0].removeprefix('name: ')
        check_path = CHECK.relative_to(REPO).as_posix()
        pages = (WORKFLOWS / 'publish-pages.yml').read_text(encoding='utf-8')
        self.assertRegex(pages, rf'(?m)^  workflow_run:\n    workflows: \[{re.escape(check_name)}\]$')
        self.assertRegex(pages, rf"(?m)^      github\.event\.workflow_run\.path == '{re.escape(check_path)}'$")
