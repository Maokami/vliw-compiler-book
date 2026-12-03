"""Refresh the manuscript repository's factual maintenance issue."""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.request import Request

import sync_feedback as sync
from pages_reconcile import read_release

REPO = sync.REPOSITORY
API = f'repos/{REPO}'
URL = f'https://github.com/{REPO}'
LABEL = 'maintenance-dashboard'
TITLE = '[Maintenance] 교재 운영 현황'
LABELS_PATH = Path(__file__).resolve().parents[1] / '.github/labels.json'
STALE_AUTOMATION = (timedelta(hours=48), '48시간')
STALE_RESEARCH = (timedelta(days=8), '8일')
STALE_PUBLICATION = timedelta(hours=1)
WORKFLOWS = (
    ('독자 의견 동기화', 'feedback-sync.yml', '', STALE_AUTOMATION),
    ('Artifact 가져오기', 'artifact-import.yml', '', STALE_AUTOMATION),
    ('Continuous AI', 'continuous-ai.yml', '', STALE_AUTOMATION),
    # Publication is triggered on demand. Release divergence measures its delay.
    ('Pages 게시', 'publish-pages.yml', '', None),
    ('Pages 게시 보정', 'reconcile-pages.yml', '', STALE_AUTOMATION),
    ('주간 연구', 'continuous-ai.yml', 'schedule', STALE_RESEARCH),
)
FAILURES = {'failure', 'startup_failure', 'timed_out', 'action_required'}
RUN_STATES = {
    'success': '성공', 'failure': '실패', 'startup_failure': '시작 실패', 'timed_out': '시간 초과',
    'action_required': '조치 필요', 'cancelled': '취소', 'skipped': '생략', 'neutral': '중립',
    'stale': '만료', 'queued': '대기', 'waiting': '대기', 'pending': '대기',
    'requested': '대기', 'in_progress': '실행 중',
}


@dataclass(frozen=True)
class PullRequest:
    number: int
    bot: bool
    draft: bool
    head: str
    check: str


@dataclass(frozen=True)
class Automation:
    name: str
    last_success: datetime | None
    latest_state: str
    latest_id: int | None
    success_window: tuple[timedelta, str] | None


@dataclass(frozen=True)
class Snapshot:
    pull_requests: list[PullRequest]
    feedback_counts: dict[str, int]
    questions: list[int]
    automations: list[Automation]
    main: str
    main_committed_at: datetime
    release: str


class GitHub:
    def __init__(self, dry_run: bool):
        self.dry_run = dry_run

    def request(self, path: str, *options: str, data: Any = None) -> Any:
        result = subprocess.run(
            ['gh', 'api', path, *options], input=None if data is None else json.dumps(data),
            capture_output=True, text=True, timeout=30, check=False,
        )
        if result.returncode:
            detail = '요청 실패'
            if data is None and result.stderr:
                detail = result.stderr.splitlines()[0][:200]
            raise RuntimeError(f'GitHub API {path}: {detail}')
        return json.loads(result.stdout)

    def get(self, path: str) -> Any:
        return self.request(path)

    def pages(self, path: str) -> list[dict]:
        separator = '&' if '?' in path else '?'
        pages = self.request(path + separator + 'per_page=100', '--paginate', '--slurp')
        if not isinstance(pages, list) or not pages or any(not isinstance(page, list) for page in pages):
            raise ValueError(f'잘못된 페이지 응답: {path}')
        return [item for page in pages for item in page]

    def write(self, path: str, method: str, data: dict) -> None:
        if self.dry_run:
            raise RuntimeError('dry-run 중 쓰기 요청')
        self.request(path, '--method', method, '--input', '-', data=data)

    def read_release(self) -> str:
        return read_release()

    def discussion(self, number: int) -> dict:
        # The mirror omits accepted answers. Read only numbered public discussions with no token.
        public_repo = sync.PUBLIC_URL.removeprefix('https://github.com/')
        url = f'https://api.github.com/repos/{public_repo}/discussions/{number}'
        request = Request(url, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'vliw-book-maintenance-status'})
        with sync.build_opener(sync.NoRedirect()).open(request, timeout=10) as response:
            return sync.load_json(response.read(sync.MAX_RESPONSE + 1))


def positive_number(value: int) -> int:
    if type(value) is not int or value < 1:
        raise ValueError('잘못된 GitHub 항목 번호')
    return value


def commit_sha(value: str) -> str:
    if not re.fullmatch(r'[a-f0-9]{40}', value):
        raise ValueError('잘못된 커밋 SHA')
    return value


def api_time(value: str) -> datetime:
    return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def latest_run(api: GitHub, workflow: str, query: str) -> dict | None:
    runs = api.get(f'{API}/actions/workflows/{workflow}/runs?{query}&per_page=1')['workflow_runs']
    if not isinstance(runs, list) or len(runs) > 1:
        raise ValueError(f'잘못된 워크플로 실행 응답: {workflow}')
    return runs[0] if runs else None


def run_state(run: dict) -> str:
    return (run['conclusion'] or 'unknown') if run['status'] == 'completed' else run['status']


def pull_request_status(api: GitHub, raw: dict) -> PullRequest:
    sha = commit_sha(raw['head']['sha'])
    run = latest_run(api, 'check.yml', f'event=pull_request&head_sha={sha}')
    return PullRequest(positive_number(raw['number']), raw['user']['type'] == 'Bot', raw['draft'], sha,
                       run_state(run) if run else 'missing')


def automation_status(
    api: GitHub, name: str, workflow: str, event: str, success_window: tuple[timedelta, str] | None,
) -> Automation:
    query = f'branch=main&event={event}' if event else 'branch=main'
    latest = latest_run(api, workflow, query)
    success = latest_run(api, workflow, query + '&status=success')
    return Automation(name, api_time(success['updated_at']) if success else None,
                      run_state(latest) if latest else 'missing',
                      positive_number(latest['id']) if latest else None, success_window)


def label_names(issue: dict) -> set[str]:
    return {label['name'] for label in issue['labels']}


def dashboard_issue(issues: list[dict]) -> dict | None:
    candidates = [item for item in issues if item['title'] == TITLE or LABEL in label_names(item)]
    if not candidates:
        return None
    if len(candidates) != 1 or candidates[0]['title'] != TITLE or LABEL not in label_names(candidates[0]):
        raise ValueError('상태판 이슈의 제목과 라벨이 하나의 이슈를 가리켜야 합니다')
    return candidates[0]


def question_unanswered(api: GitHub, number: int) -> bool:
    discussion = api.discussion(positive_number(number))
    if discussion['number'] != number or discussion['state'] not in ('open', 'closed'):
        raise ValueError(f'잘못된 공개 Discussion 응답: {number}')
    answer = discussion['answer_chosen_at']
    if answer is not None:
        api_time(answer)
    return discussion['state'] == 'open' and discussion['category']['slug'] == 'q-a' and answer is None


def collect(api: GitHub, issues: list[dict], states: list[str]) -> Snapshot:
    counts: Counter[str] = Counter()
    questions = []
    mirrors = sync.mirror_index([issue for issue in issues if sync.LABEL in label_names(issue)])
    for issue in mirrors.values():
        counts.update(label_names(issue))
        mirror = sync.parse_issue(issue['body'])
        if (issue['state'] == 'open' and mirror.get('source') == 'public-discussion'
                and mirror['status'] == 'open' and question_unanswered(api, mirror['number'])):
            questions.append(mirror['number'])

    prs = [pull_request_status(api, pull) for pull in api.pages(f'{API}/pulls?state=open')]
    automations = [automation_status(api, *source) for source in WORKFLOWS]
    main = api.get(f'{API}/commits/main')
    return Snapshot(
        prs, {state: counts[state] for state in states}, questions, automations, commit_sha(main['sha']),
        api_time(main['commit']['committer']['date']), api.read_release(),
    )


def state_text(state: str) -> str:
    return RUN_STATES.get(state, '실행 기록 없음' if state == 'missing' else '상태 확인 필요')


def warnings(data: Snapshot, now: datetime) -> list[str]:
    lines = []
    for workflow in data.automations:
        if workflow.success_window is not None:
            duration, label = workflow.success_window
            if workflow.last_success is None:
                lines.append(f'{workflow.name} · 성공 기록 없음')
            elif now - workflow.last_success > duration:
                lines.append(f'{workflow.name} · {label} 넘게 성공 없음')
        if workflow.latest_state in FAILURES:
            lines.append(f'{workflow.name} · 최근 실행 {state_text(workflow.latest_state)} · '
                         f'`{URL}/actions/runs/{workflow.latest_id}`')
    if data.main != data.release and now - data.main_committed_at > STALE_PUBLICATION:
        lines.append('Pages 게시본이 main보다 1시간 넘게 뒤처짐')
    needs_maintainer = data.feedback_counts.get('feedback:needs-maintainer', 0)
    if needs_maintainer:
        lines.append(f'운영자 판단 대기 의견 미러 · {needs_maintainer}개')
    return lines


def render(data: Snapshot, now: datetime) -> str:
    lines = ['## 교재 운영 현황', '', f'### 열린 PR · {len(data.pull_requests)}개', '',
             '| PR | 작성자 | head | Textbook check | 검사 URL |', '| --- | --- | --- | --- | --- |']
    for pr in sorted(data.pull_requests, key=lambda pr: pr.number):
        author = '봇' if pr.bot else '사람'
        if pr.draft:
            author += ' · 초안'
        check = '검사 기록 없음' if pr.check == 'missing' else state_text(pr.check)
        lines.append(f'| `#{pr.number}` | {author} | `{pr.head[:7]}` | {check} | `{URL}/pull/{pr.number}/checks` |')
    if not data.pull_requests:
        lines.append('| 없음 | | | | |')

    lines += ['', '### 독자 의견 미러 · 열린 이슈와 닫힌 이슈', '', '| 상태 | 수 |', '| --- | ---: |']
    lines.extend(f'| `{state}` | {count} |' for state, count in data.feedback_counts.items())
    lines += ['', f'### 미답 공개판 Q&A · {len(data.questions)}개', '']
    lines.extend(f'- `#{number}` · `{sync.PUBLIC_URL}/discussions/{number}`' for number in sorted(data.questions))
    lines += ['', '### 자동화', '', '| 워크플로 | 마지막 성공(UTC) | 최근 실행 |', '| --- | --- | --- |']
    for workflow in data.automations:
        success = f'{workflow.last_success:%Y-%m-%d %H:%M UTC}' if workflow.last_success else '없음'
        state = state_text(workflow.latest_state)
        lines.append(f'| {workflow.name} | {success} | {state} |')

    comparison = '원고와 게시본 일치' if data.main == data.release else '원고와 게시본 불일치'
    lines += ['', '### Pages 게시', '', f'- main HEAD · `{data.main}`',
              f'- 공개 release.json · `{data.release}`', f'- {comparison}', '',
              '### 멈춘 것·결정할 것', '']
    lines.extend('- ' + line for line in (warnings(data, now) or ['현재 경고 없음']))
    return '\n'.join(lines) + '\n'


def refresh(api: GitHub, now: datetime, *, dry_run: bool = False) -> tuple[str, str]:
    declarations = json.loads(LABELS_PATH.read_text(encoding='utf-8'))
    label = next(item for item in declarations if item['name'] == LABEL)
    states = [item['name'] for item in declarations if item['name'].startswith('feedback:')]
    issues = [issue for issue in api.pages(f'{API}/issues?state=all') if 'pull_request' not in issue]
    board = dashboard_issue(issues)
    needs_label = board is None and LABEL not in {item['name'] for item in api.pages(f'{API}/labels')}
    body = render(collect(api, issues, states), now)
    if dry_run:
        return 'dry-run', body
    if board is not None:
        if board['body'] == body:
            return 'unchanged', body
        api.write(f'{API}/issues/{positive_number(board["number"])}', 'PATCH', {'body': body})
        return 'updated', body
    if needs_label:
        api.write(f'{API}/labels', 'POST', label)
    api.write(f'{API}/issues', 'POST', {'title': TITLE, 'labels': [LABEL], 'body': body})
    return 'created', body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='render the board without writing')
    args = parser.parse_args(argv)
    try:
        result, body = refresh(GitHub(args.dry_run), datetime.now(timezone.utc), dry_run=args.dry_run)
    except (OSError, HTTPException, subprocess.TimeoutExpired, RuntimeError, ValueError, KeyError, TypeError) as error:
        print(f'상태판 갱신 실패: {error}', file=sys.stderr)
        return 1
    print(body if args.dry_run else f'상태판: {result}', end='' if args.dry_run else '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
