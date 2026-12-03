"""Check the PR-only App token policy against the checked-in workflows and HTTP requests."""
import io
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from test_cloud_artifact import cloud
from test_continuous_ai import ai
from test_continuous_ai_candidate import jobs, steps

WORKFLOWS = Path(__file__).resolve().parents[1] / '.github/workflows'
WRITERS = {
    'continuous-ai.yml': ('draft', 'continuous_ai'),
    'artifact-import.yml': ('review', 'cloud_artifact'),
}
APP_ACTION = 'actions/create-github-app-token'
APP_SHA = '64ab729a6294000f5aa4a4bc0b73d1f32bc45510'
APP_INPUTS = ('vars.TEXTBOOK_APP_CLIENT_ID', 'secrets.TEXTBOOK_APP_PRIVATE_KEY')
PR_TOKEN = "${{ steps.pr_app.outcome == 'skipped' && github.token || steps.pr_app.outputs.token }}"


class WorkflowPolicy(unittest.TestCase):
    def test_only_pr_writers_can_issue_or_consume_the_app_token(self):
        observed = set()
        for source in sorted(WORKFLOWS.glob('*.yml')) + sorted(WORKFLOWS.glob('*.yaml')):
            workflow = source.read_text()
            with self.subTest(workflow=source.name):
                if source.name not in WRITERS:
                    for marker in (APP_ACTION, *APP_INPUTS, 'GH_PR_TOKEN', 'steps.pr_app.'):
                        self.assertNotIn(marker, workflow)
                    continue
                observed.add(source.name)
                job, script = WRITERS[source.name]
                writer = jobs(workflow)[job]
                outside = workflow.replace(writer, '', 1)
                for marker in (APP_ACTION, *APP_INPUTS, 'GH_PR_TOKEN', 'steps.pr_app.'):
                    self.assertNotIn(marker, outside)
                writer_steps = steps(writer)
                self.assertGreaterEqual(len(writer_steps), 4, 'Missing PR App token steps')
                config, mint, identity, create = writer_steps[-4:]
                condition = ' && '.join(f"{name} != ''" for name in APP_INPUTS)
                self.assertEqual(config, 'id: pr_app_config\n'
                                 f'        env:\n          CONFIGURED: ${{{{ {condition} }}}}\n'
                                 '        run: |\n          echo "configured=$CONFIGURED" >> "$GITHUB_OUTPUT"\n')
                self.assertEqual(mint, 'id: pr_app\n'
                                 "        if: steps.pr_app_config.outputs.configured == 'true'\n"
                                 f'        uses: {APP_ACTION}@{APP_SHA} # v3.3.0\n'
                                 '        with:\n'
                                 '          client-id: ${{ vars.TEXTBOOK_APP_CLIENT_ID }}\n'
                                 '          private-key: ${{ secrets.TEXTBOOK_APP_PRIVATE_KEY }}\n'
                                 '          permission-contents: write\n'
                                 '          permission-pull-requests: write\n')
                self.assertIn("if: steps.pr_app.outcome == 'success'\n", identity)
                self.assertIn('APP_SLUG: ${{ steps.pr_app.outputs.app-slug }}', identity)
                self.assertIn("[ \"$APP_SLUG\" != 'maokami-pl-textbook' ]", identity)
                self.assertIn('exit 1', identity)
                self.assertEqual([line for line in create.splitlines()[1:] if line.startswith('        ')], ['        env:',
                    '          GH_TOKEN: ${{ github.token }}', f'          GH_PR_TOKEN: {PR_TOKEN}',
                    f'        run: python3 tools/{script}.py draft'])
                self.assertEqual(len(re.findall(r'steps\.pr_app\.outputs\.token\b', workflow)), 1)
                self.assertEqual(workflow.count('GH_PR_TOKEN'), 1)
                self.assertEqual(workflow.count(APP_ACTION), 1)
                for credential in APP_INPUTS:
                    self.assertEqual(workflow.count(credential), 2)
                self.assertNotIn('continue-on-error:', writer)
        self.assertEqual(observed, set(WRITERS))


class ApiTokenScope(unittest.TestCase):
    def test_only_post_to_pulls_uses_the_optional_app_token(self):
        for module, call in ((ai, ai.github), (cloud, cloud.api)):
            for app_env, expected in (({}, 'job-token'), ({'GH_PR_TOKEN': 'app-token'}, 'app-token')):
                with self.subTest(module=module.__name__, app_configured=bool(app_env)), \
                        patch.dict(os.environ, {'GITHUB_REPOSITORY': cloud.REPO, 'GH_TOKEN': 'job-token', **app_env}, clear=True), \
                        patch.object(ai, 'urlopen') as urlopen, patch.object(cloud, 'build_opener') as opener:
                    open_http = urlopen if module is ai else opener.return_value.open
                    for path, payload, token in (
                        ('/pulls', None, 'job-token'),
                        ('/git/refs', {'ref': 'refs/heads/example'}, 'job-token'),
                        ('/issues/7', None, 'job-token'),
                        ('/pulls', {'draft': True}, expected),
                    ):
                        open_http.return_value = io.BytesIO(b'{}')
                        call(path, payload)
                        request = open_http.call_args.args[0]
                        self.assertEqual(request.get_header('Authorization'), 'Bearer ' + token)
