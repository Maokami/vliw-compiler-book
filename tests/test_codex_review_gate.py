"""Exercise the same evaluator loaded by the Codex review workflow."""

import json
import os
import re
import subprocess
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest.mock import patch

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/codex-review-gate.yml"
HEAD, OLD = "a" * 40, "b" * 40
CODEX = {"__typename": "Bot", "login": "chatgpt-codex-connector"}
HUMAN = {"__typename": "User", "login": "maintainer"}
PR = {"state": "OPEN", "headRefOid": HEAD, "isDraft": False, "author": HUMAN}


def load_gate(module_name="codex_review_gate"):
    workflow = WORKFLOW.read_text(encoding="utf-8")
    step = workflow.index("      - id: evaluate\n")
    marker = "        run: |\n"
    start = workflow.index(marker, step) + len(marker)
    evaluator = "\n" * workflow.count("\n", 0, start) + textwrap.dedent(workflow[start:])
    gate = types.ModuleType(module_name)
    exec(compile(evaluator, str(WORKFLOW), "exec"), gate.__dict__)  # noqa: S102
    return gate


def comment(commit=HEAD, status="completed", unresolved=False, *, any_findings=False, **fields):
    payload = {"code_review": {"commit_sha": commit, "status": status, "has_unresolved_findings": unresolved,
                               "has_any_findings": any_findings}}
    return {"author": CODEX, "editor": None, "body": f"<!-- codex-review-state:v1 {json.dumps(payload)} -->",
            "updatedAt": "2026-12-13T00:01:00Z", "lastEditedAt": None} | fields


def graphql_pr(pr):
    return {"data": {"repository": {"pullRequest": pr}}}


def connection_page(connection, nodes, cursor=None):
    page = {"nodes": nodes, "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}
    return graphql_pr({connection: page})


def thread(*, resolved=False, outdated=False, author=CODEX, original=OLD,
           created="2026-12-13T00:00:00Z", replies=(), count=None, has_next=False, thread_id="PRRT_test"):
    first = {"author": author, "createdAt": created, "originalCommit": {"oid": original} if original else None}
    nodes = [first, *(first | {"author": reply} for reply in replies)]
    return {"id": thread_id, "isResolved": resolved, "isOutdated": outdated,
            "comments": {"nodes": nodes, "totalCount": len(nodes) if count is None else count,
                         "pageInfo": {"hasNextPage": has_next}}}


class CodexReviewGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gate = load_gate()

    def refresh_threads(self, summaries, threads, *, fresh=None, mutation=None, after_resolve=None, pr=PR):
        mutations = []
        resolved = set()

        def response(*args):
            if args[0].startswith("repos/"):
                self.assertIn(f"/commits/{HEAD}/status?", args[0])
                return [{"statuses": []}]
            query = args[2]
            if "resolveReviewThread" in query:
                mutations.append(args)
                if isinstance(mutation, subprocess.CalledProcessError):
                    raise mutation
                if mutation is not None:
                    return mutation
                resolved.add(args[-1].removeprefix("id="))
                return {"data": {"resolveReviewThread": {"thread": {"isResolved": True}}}}
            if "node(id:" in query:
                if isinstance(fresh, subprocess.CalledProcessError):
                    raise fresh
                row = next(row for row in threads if args[-1] == f'id={row["id"]}')
                return {"data": {"node": (row | {"pullRequest": pr}) if fresh is None else fresh}}
            if "reviewThreads(" in query:
                rows = [row | {"isResolved": row["isResolved"] or row["id"] in resolved} for row in threads]
                if resolved and after_resolve is not None:
                    rows = after_resolve
                return connection_page("reviewThreads", rows)
            if "comments(first:" in query:
                return connection_page("comments", summaries)
            return graphql_pr(pr)

        with (patch.dict(os.environ, {"GITHUB_EVENT_NAME": "issue_comment"}),
              patch.object(self.gate.subprocess, "check_output", side_effect=lambda args, **_: json.dumps(response(*args[2:]))),
              patch.object(self.gate, "publish") as publish,
              patch("builtins.print") as log):
            self.gate.refresh("owner/repo", 5)
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[:3], ("owner/repo", 5, HEAD))
        return [args[-1] for args in mutations], publish.call_args.args[3], log

    def test_auto_resolves_only_eligible_old_threads_and_publishes_success_immediately(self):
        threads = [thread(replies=(CODEX,)), thread(thread_id="PRRT_other")]
        mutations, state, _ = self.refresh_threads([comment(editor=CODEX)], threads)
        self.assertEqual(mutations, ["id=PRRT_test", "id=PRRT_other"])
        self.assertEqual(state, "success")
        mutations, state, _ = self.refresh_threads([comment()], [*threads, thread(original=HEAD, thread_id="PRRT_head")])
        self.assertEqual(mutations, ["id=PRRT_test", "id=PRRT_other"])
        self.assertEqual(state, "failure")

    def test_auto_resolve_safety_conditions(self):
        marker = comment()
        target = thread()
        for name, summary, candidate, pr, expected in (
            ("draft", marker, target, PR | {"isDraft": True}, "pending"),
            ("old summary", comment(OLD), target, PR, "failure"),
            ("incomplete review", comment(status="in_progress"), target, PR, "failure"),
            ("summary has unresolved findings", comment(unresolved=True), target, PR, "failure"),
            ("summary has findings", comment(any_findings=True), target, PR, "failure"),
            ("missing any-findings flag", comment(body=marker["body"].replace(', "has_any_findings": false', "")),
             target, PR, "failure"),
            ("missing unresolved flag", comment(body=marker["body"].replace(', "has_unresolved_findings": false', "")),
             target, PR, "failure"),
            ("human editor", comment(editor=HUMAN), target, PR, "failure"),
            ("human author", comment(author=HUMAN), target, PR, "failure"),
            ("current head thread", marker, thread(original=HEAD), PR, "failure"),
            ("missing original commit", marker, thread(original=None), PR, "failure"),
            ("missing created time", marker, thread(created=None), PR, "failure"),
            ("equal timestamp", marker, thread(created=marker["updatedAt"]), PR, "failure"),
            ("newer thread", marker, thread(created="2026-12-13T00:02:00Z"), PR, "failure"),
            ("human reply", marker, thread(replies=(HUMAN,)), PR, "failure"),
            ("unknown reply author", marker, thread(replies=(None,)), PR, "failure"),
            ("other bot reply", marker, thread(replies=(CODEX | {"login": "other-bot"},)), PR, "failure"),
            ("human first with Codex reply", marker, thread(author=HUMAN, replies=(CODEX,)), PR, "success"),
            ("truncated comment count", marker, thread(count=2), PR, "failure"),
            ("inconsistent comment count", marker, thread(count=0), PR, "failure"),
            ("another comment page", marker, thread(has_next=True), PR, "failure"),
            ("already resolved", marker, thread(resolved=True), PR, "success"),
            ("outdated", marker, thread(outdated=True), PR, "success"),
        ):
            with self.subTest(name=name):
                ids, state, _ = self.refresh_threads([summary], [candidate], pr=pr)
                self.assertEqual(ids, [])
                self.assertEqual(state, expected)

    def test_codex_replies_need_old_commit_and_timestamp_evidence(self):
        for replacement in ({"originalCommit": None}, {"originalCommit": {"oid": HEAD}},
                            {"createdAt": comment()["updatedAt"]}):
            with self.subTest(replacement=replacement):
                candidate = thread(replies=(CODEX,))
                candidate["comments"]["nodes"][1].update(replacement)
                ids, state, _ = self.refresh_threads([comment()], [candidate])
                self.assertEqual(ids, [])
                self.assertEqual(state, "failure")

    def test_auto_resolve_reads_back_threads_before_success(self):
        old_thread = thread()
        for threads in ([old_thread], [thread(original=HEAD, thread_id="PRRT_new")]):
            with self.subTest(threads=threads):
                ids, state, _ = self.refresh_threads([comment()], [old_thread], after_resolve=threads)
                self.assertEqual(ids, ["id=PRRT_test"])
                self.assertEqual(state, "failure")

    def test_auto_resolve_rechecks_head_and_human_replies_before_mutation(self):
        for fresh in (thread() | {"pullRequest": PR | {"headRefOid": OLD}},
                      thread() | {"pullRequest": PR | {"isDraft": True}},
                      thread(replies=(HUMAN,)) | {"pullRequest": PR},
                      {},
                      subprocess.CalledProcessError(1, ["gh", "api", "graphql"], stderr="HTTP 403")):
            with self.subTest(fresh=fresh):
                ids, state, _ = self.refresh_threads([comment()], [thread()], fresh=fresh)
                self.assertEqual(ids, [])
                self.assertEqual(state, "failure")

    def test_auto_resolve_keeps_thread_open_without_confirmed_mutation(self):
        errors = [{"message": "Resource not accessible by integration"}]
        for result in (subprocess.CalledProcessError(1, ["gh", "api", "graphql"], stderr="HTTP 403"),
                       {"data": {"resolveReviewThread": {"thread": {"isResolved": False}}}},
                       {"errors": errors},
                       {"errors": errors, "data": {"resolveReviewThread": {"thread": {"isResolved": True}}}}):
            with self.subTest(result=result):
                mutations, state, log = self.refresh_threads([comment()], [thread()], mutation=result)
                self.assertEqual(mutations, ["id=PRRT_test"])
                self.assertEqual(state, "failure")
                self.assertIn("::warning::", str(log.call_args_list))

    def test_workflow_contract(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        triggers = workflow.split("on:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(set(re.findall(r"^  (\w+):", triggers, re.MULTILINE)), {
            "pull_request", "pull_request_review", "issue_comment", "workflow_dispatch", "schedule",
        })
        self.assertIn("    - cron: '*/30 * * * *'\n", triggers)
        publish = workflow.split("  publish:\n", 1)[1]
        permissions = publish.split("    permissions:\n", 1)[1].split("    strategy:", 1)[0]
        self.assertEqual(dict(re.findall(r"^      ([\w-]+): (\w+)", permissions, re.MULTILINE)), {
            "contents": "read", "statuses": "write", "pull-requests": "write",
        })
        self.assertNotRegex(workflow, r"(?m)^\s*(?:- )?uses:")
        self.assertNotIn("git checkout", workflow)

    def test_decision(self):
        human = HUMAN
        automation = {"login": "maokami-pl-textbook", "__typename": "Bot"}
        clean = comment()
        without_findings = json.dumps({"code_review": {"commit_sha": HEAD, "status": "completed"}})
        cases = [
            ("draft", True, automation, [clean], [thread()], False, "pending"),
            ("pending", False, human, [], [], False, "pending"),
            ("in progress", False, human, [comment(status="in_progress")], [], False, "pending"),
            ("stale commit", False, human, [comment(OLD)], [], False, "pending"),
            ("unresolved findings", False, human, [comment(unresolved=True)], [], False, "failure"),
            ("unresolved thread", False, human, [clean], [thread()], False, "failure"),
            ("clean completed", False, human, [clean], [thread(resolved=True), thread(outdated=True),
                                                         thread(author=CODEX | {"login": "unrelated"})], False, "success"),
            ("automation PR", False, automation, [], [], False, "success"),
            ("actions automation", False, {"login": "github-actions", "__typename": "Bot"},
             [], [], False, "success"),
            ("unrelated textbook bot", False, {"login": "maokami-other-textbook", "__typename": "Bot"},
             [], [], False, "pending"),
            ("automation reviewed", False, automation, [], [], True, "pending"),
            ("automation with outdated thread", False, automation, [], [thread(outdated=True)], False, "pending"),
            ("automation lookalike", False, {"login": automation["login"], "__typename": "User"},
             [], [], False, "pending"),
            ("lookalike thread", False, human, [clean], [thread(author=CODEX | {"__typename": "User"})],
             False, "success"),
            ("lookalike marker", False, human, [comment(author=CODEX | {"__typename": "User"})],
             [], False, "pending"),
            ("lookalike editor", False, human, [comment(editor=CODEX | {"__typename": "User"})],
             [], False, "pending"),
            ("forged marker", False, human,
             [comment(author={"__typename": "User", "login": "maintainer"})], [], False, "pending"),
            ("user edited marker", False, human,
             [comment(editor={"__typename": "User", "login": "someone"})], [], False, "pending"),
            ("user edit cannot restore an older passing summary", False, human,
             [clean, comment(editor={"__typename": "User", "login": "someone"}, updatedAt="2026-12-13T00:02:00Z")],
             [], False, "pending"),
            ("other bot edited marker", False, human,
             [comment(editor={"__typename": "Bot", "login": "other-app"})], [], False, "pending"),
            ("connector edited marker", False, human, [comment(editor=CODEX)], [], False, "success"),
            ("completed marker without findings field", False, human,
             [comment(body=f"<!-- codex-review-state:v1 {without_findings} -->")],
             [], False, "pending"),
            ("broken JSON", False, human, [comment(body="<!-- codex-review-state:v1 {broken} -->")],
             [], False, "pending"),
            ("unclosed marker", False, human, [comment(body="<!-- codex-review-state:v1 {}")],
             [], False, "pending"),
            ("malformed latest summary", False, human,
             [clean, comment(body="<!-- codex-review-state:v1 {} -->")],
             [], False, "pending"),
            ("non-object summary payload", False, human, [comment(body="<!-- codex-review-state:v1 [] -->")],
             [], False, "pending"),
            ("latest edit wins", False, human,
             [comment(editor=CODEX, lastEditedAt="2026-12-13T00:01:00Z"), comment(unresolved=True)],
             [], False, "success"),
        ]
        for name, draft, user, comments, threads, reviewed, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(self.gate.decision(draft, HEAD, user, comments, threads, reviewed)[0], expected)

    def test_codex_login_requires_bot_type(self):
        self.assertFalse(self.gate.is_codex({"__typename": "User", "login": "chatgpt-codex-connector"}))

    def test_status_permission_denial(self):
        for stderr, allowed in (
            ("gh: Resource not accessible by integration (HTTP 403)", True),
            ("gh: API rate limit exceeded (HTTP 403)", False),
            ("gh: Unprocessable Entity (HTTP 422)", False),
        ):
            with self.subTest(stderr=stderr), patch.object(self.gate.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 1, stdout="", stderr=stderr)
                if allowed:
                    with patch("builtins.print") as notice:
                        self.gate.publish("owner/repo", 5, HEAD, "pending", "Waiting")
                        self.assertIn("::notice::", notice.call_args.args[0])
                else:
                    with self.assertRaises(subprocess.CalledProcessError):
                        self.gate.publish("owner/repo", 5, HEAD, "pending", "Waiting")
                self.assertIn(f"repos/owner/repo/statuses/{HEAD}", run.call_args.args[0])
                self.assertIn("context=Codex review", run.call_args.args[0])

    def test_publish_sends_status_to_current_commit(self):
        with (patch.object(self.gate.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
              patch("builtins.print")):
            self.gate.publish("owner/repo", 5, HEAD, "success", "Review completed")
        self.assertEqual(run.call_args.args[0], [
            "gh", "api", "--method", "POST", f"repos/owner/repo/statuses/{HEAD}",
            "-f", "context=Codex review", "-f", "state=success", "-f", "description=Review completed",
        ])

    def test_review_threads_pagination(self):
        first = {"nodes": [thread(resolved=True)], "pageInfo": {"hasNextPage": True, "endCursor": "next"}}
        final = {"nodes": [thread()], "pageInfo": {"hasNextPage": False, "endCursor": "last"}}
        responses = [{"data": {"repository": {"pullRequest": {"reviewThreads": page}}}} for page in (first, final)]
        with patch.object(self.gate, "api", side_effect=responses) as api:
            threads = self.gate.review_threads("owner/repo", 5)
        self.assertEqual(threads, first["nodes"] + final["nodes"])
        self.assertIn("cursor=next", api.call_args.args)

    def test_refresh_reads_comment_editor_across_graphql_pages(self):
        pr = graphql_pr(PR)
        edited = comment(editor={"__typename": "User", "login": "someone"}, updatedAt="2026-12-13T00:02:00Z")
        responses = [pr, connection_page("comments", [comment()], "next"),
                     connection_page("comments", [edited]), connection_page("reviewThreads", []), pr, []]
        with (patch.object(self.gate.subprocess, "check_output", side_effect=map(json.dumps, responses)) as gh,
              patch.object(self.gate, "publish") as publish):
            self.gate.refresh("owner/repo", 5)
        publish.assert_called_once_with("owner/repo", 5, HEAD, "pending", "Waiting for Codex review on current HEAD")
        first, first_page, next_page = (call.args[0] for call in gh.call_args_list[:3])
        self.assertEqual(first[:3], ["gh", "api", "graphql"])
        self.assertIn("isDraft", first[4])
        self.assertIn("headRefOid", first[4])
        self.assertIn("comments(first: 100, after: $cursor)", first_page[4])
        self.assertIn("editor { __typename login }", first_page[4])
        self.assertIn("cursor=next", next_page)

    def test_refresh_rejects_graphql_partial_evidence(self):
        pr = graphql_pr(PR)
        partial = connection_page("comments", [comment()]) | {"errors": [{"message": "Could not read editor"}]}

        def response(path, *args):
            if path != "graphql":
                return []
            if "comments(first: 100" in args[1]:
                return partial
            if "reviewThreads(" in args[1]:
                return connection_page("reviewThreads", [])
            return pr

        with (patch.object(self.gate, "api", side_effect=response),
              patch.object(self.gate, "publish") as publish,
              self.assertRaisesRegex(ValueError, "incomplete pull request evidence")):
            self.gate.refresh("owner/repo", 5)
        publish.assert_called_once_with("owner/repo", 5, HEAD, "pending", "Could not read Codex review evidence")

    def test_refresh_distinguishes_draft_closed_and_reviewed_automation_prs(self):
        draft = graphql_pr(PR | {"isDraft": True})
        closed = graphql_pr(PR | {"state": "MERGED"})
        automation = graphql_pr(PR | {"author": {"__typename": "Bot", "login": "maokami-pl-textbook"}})
        comments = connection_page("comments", [])
        threads = connection_page("reviewThreads", [])
        reviews = [[{"user": {"type": "Bot", "login": "chatgpt-codex-connector[bot]"}}]]
        for name, responses, expected in (
            ("closed", [closed], None),
            ("draft", [draft, draft, []], "pending"),
            ("reviewed automation", [automation, comments, threads, reviews, automation, []], "pending"),
            ("unreviewed automation", [automation, comments, threads, [[]], automation, []], "success"),
        ):
            with (self.subTest(name=name),
                  patch.object(self.gate, "api", side_effect=responses) as api,
                  patch.object(self.gate, "publish") as publish):
                self.gate.refresh("owner/repo", 5)
                self.assertEqual(api.call_count, len(responses))
                if expected is None:
                    publish.assert_not_called()
                else:
                    self.assertEqual(publish.call_args.args[3], expected)

    def test_refresh_stays_on_current_head_and_recovers_read_failure(self):
        pr = graphql_pr(PR)
        for replacement in ({"headRefOid": OLD}, {"isDraft": True}, {"state": "CLOSED"}):
            with (self.subTest(replacement=replacement),
                  patch.object(self.gate, "api", side_effect=[pr, connection_page("comments", [comment()]), graphql_pr(PR | replacement)]),
                  patch.object(self.gate, "review_threads", return_value=[]),
                  patch.object(self.gate, "publish") as publish):
                self.gate.refresh("owner/repo", 5)
                publish.assert_not_called()

        api_error = subprocess.CalledProcessError(1, ["gh", "api"])
        with patch.object(self.gate, "api", side_effect=[pr, api_error, pr, []]), patch.object(self.gate, "publish") as publish:
            with self.assertRaises(subprocess.CalledProcessError):
                self.gate.refresh("owner/repo", 5)
            publish.assert_called_once_with("owner/repo", 5, HEAD, "pending", "Could not read Codex review evidence")

        with (patch.object(self.gate, "api", side_effect=[pr, connection_page("comments", [comment()]), pr, []]),
              patch.object(self.gate, "review_threads", return_value=[]),
              patch.object(self.gate, "publish") as publish):
            self.gate.refresh("owner/repo", 5)
            publish.assert_called_once_with("owner/repo", 5, HEAD, "success", "Codex review completed on current HEAD")

    def test_event_entry_points(self):
        with tempfile.TemporaryDirectory() as temp:
            event = Path(temp) / "event.json"
            env = {"GITHUB_EVENT_PATH": str(event), "GITHUB_REPOSITORY": "owner/repo"}
            for name, payload, requested, number in (
                ("pull_request", {"pull_request": {"number": 5}}, "", 5),
                ("pull_request_review", {"pull_request": {"number": 6}}, "", 6),
                ("issue_comment", {"issue": {"number": 7, "pull_request": {}}}, "", 7),
                ("workflow_dispatch", {}, "8", 8),
            ):
                event.write_text(json.dumps(payload), encoding="utf-8")
                with (self.subTest(event=name),
                      patch.dict(os.environ, env | {"GITHUB_EVENT_NAME": name, "REQUESTED_PR": requested}),
                      patch.object(self.gate, "refresh") as refresh):
                    self.gate.main()
                    refresh.assert_called_once_with("owner/repo", number)

            event.write_text("{}", encoding="utf-8")
            with (patch.dict(os.environ, env | {"GITHUB_EVENT_NAME": "workflow_dispatch", "REQUESTED_PR": "0"}),
                  self.assertRaisesRegex(SystemExit, "positive pull request number")):
                self.gate.main()
            with (patch.dict(os.environ, env | {"GITHUB_EVENT_NAME": "pull_request"}),
                  patch.object(self.gate, "refresh") as refresh):
                self.gate.main()
                refresh.assert_not_called()

    def test_runner_script_publishes_draft_pending(self):
        draft = graphql_pr(PR | {"isDraft": True})
        env = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": "owner/repo", "REQUESTED_PR": "5"}
        with (patch.dict(os.environ, env),
              patch.object(subprocess, "check_output", side_effect=map(json.dumps, [draft, draft, []])),
              patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run,
              patch("builtins.print")):
            load_gate("__main__")
        run.assert_called_once_with(
            ["gh", "api", "--method", "POST", f"repos/owner/repo/statuses/{HEAD}",
             "-f", "context=Codex review", "-f", "state=pending", "-f", "description=Draft PR: mark ready for Codex review"],
            check=False, text=True, capture_output=True,
        )

    def test_refresh_reconciles_status_without_reposting_unchanged_results(self):
        repo, number = "owner/repo", 5
        failure = "Unresolved Codex review findings"
        success = "Codex review completed on current HEAD"
        posted = {"context": "Codex review", "state": "failure", "description": failure}
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        event = Path(temp.name) / "event.json"
        event.write_text('{"schedule": "*/30 * * * *"}', encoding="utf-8")
        env = {"GITHUB_EVENT_PATH": str(event), "GITHUB_REPOSITORY": repo,
               "GITHUB_EVENT_NAME": "schedule", "REQUESTED_PR": str(number)}
        for event_name in ("schedule", "workflow_dispatch", "issue_comment"):
            if event_name == "issue_comment":
                event.write_text(json.dumps({"issue": {"number": number, "pull_request": {}}}), encoding="utf-8")
            self.assert_status_deduplication(repo, number, failure, success, posted,
                                             env | {"GITHUB_EVENT_NAME": event_name})

    def assert_status_deduplication(self, repo, number, failure, success, posted, env):
        for name, resolved, previous, latest, expected in (
            ("unchanged failure", False, [posted], PR, None),
            ("resolved thread", True, [posted], PR, ("success", success)),
            ("changed state", False, [posted | {"state": "pending"}], PR, ("failure", failure)),
            ("changed description", False, [posted | {"description": "Previous failure"}], PR, ("failure", failure)),
            ("missing status", True, [], PR, ("success", success)),
            ("head changed", True, [posted], PR | {"headRefOid": OLD}, None),
            ("ignore older equal status", False, [posted | {"state": "pending"}, posted], PR, ("failure", failure)),
        ):
            statuses = [{"statuses": [posted | {"context": "Other check"}]}, {"statuses": previous}]
            responses = [graphql_pr(PR), connection_page("comments", [comment()]),
                             connection_page("reviewThreads", [thread(resolved=resolved, original=HEAD)]),
                         graphql_pr(latest), statuses]
            with (self.subTest(name=name), patch.dict(os.environ, env),
                  patch.object(self.gate, "api", side_effect=responses) as api,
                  patch.object(self.gate, "publish") as publish):
                self.gate.main()
                if latest == PR:
                    api.assert_any_call(f"repos/{repo}/commits/{HEAD}/status?per_page=100", "--paginate", "--slurp")
                if expected is None:
                    publish.assert_not_called()
                else:
                    publish.assert_called_once_with(repo, number, HEAD, *expected)
