"""Publish a captured research result to the manuscript's fixed issue."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from continuous_ai import MAX_BYTES, SCHEMA, load_json, report, require, validate_result
from maintenance_status import API, LABELS_PATH, GitHub, label_names, positive_number
from sync_feedback import BOT, MAX_BODY

LABEL = 'research-results'
TITLE = '[Research] 주간 VLIW 조사'
MARKER = re.compile(r'<!-- book-research:[0-9a-f]{64} -->')


def render_comment(proposal: str, captured_report: str, *, base_sha: str, checked_date: str,
                   schema: dict) -> str | None:
    """Validate the captured pair and render all model-controlled text inside fences."""
    request = {'mode': 'research', 'base_sha': base_sha, 'checked_date': checked_date}
    result = validate_result(load_json(proposal), request, schema=schema)
    require(captured_report == report(result, request), 'report.md does not match the captured proposal')
    urls = sorted({source['url'] for source in result['sources']})
    if not urls:
        return None
    digest = hashlib.sha256(json.dumps(urls).encode()).hexdigest()
    body = f'<!-- book-research:{digest} -->\n' + report(result, request, fence_citations=True)
    require(len(body.encode()) <= MAX_BODY, 'Research comment exceeds byte limit')
    return body


def research_issue(api: GitHub) -> dict | None:
    # As with the maintenance dashboard, a title or label conflict stops all writes.
    candidates = [item for item in api.pages(f'{API}/issues?state=all') if 'pull_request' not in item
                  and (item['title'] == TITLE or LABEL in label_names(item))]
    if not candidates:
        return None
    if len(candidates) != 1 or candidates[0]['title'] != TITLE or LABEL not in label_names(candidates[0]):
        raise ValueError('조사 이슈의 제목과 라벨이 하나의 이슈를 가리켜야 합니다')
    return candidates[0]


def latest_marker(comments: list[dict]) -> str | None:
    # The issue comments endpoint returns oldest first. Trust only the first line of bot comments.
    for comment in reversed(comments):
        first_line = (comment.get('body') or '').partition('\n')[0]
        if (comment.get('user') or {}).get('login') == BOT and MARKER.fullmatch(first_line):
            return first_line
    return None


def publish(api: GitHub, body: str | None) -> str:
    if body is None:
        return 'no-sources'
    issue = research_issue(api)
    if issue is None:
        if LABEL not in {item['name'] for item in api.pages(f'{API}/labels')}:
            labels = json.loads(LABELS_PATH.read_text(encoding='utf-8'))
            label = next(item for item in labels if item['name'] == LABEL)
            api.write(f'{API}/labels', 'POST', label)
        issue = api.request(f'{API}/issues', '--method', 'POST', '--input', '-',
                            data={'title': TITLE, 'labels': [LABEL], 'body': '검증을 거친 조사 결과가 댓글에 쌓입니다.'})
        require(issue['title'] == TITLE and LABEL in label_names(issue), '새 조사 이슈의 제목 또는 라벨이 일치하지 않습니다')
    path = f'{API}/issues/{positive_number(issue["number"])}/comments'
    if latest_marker(api.pages(path)) == body.partition('\n')[0]:
        return 'unchanged'
    api.write(path, 'POST', {'body': body})
    return 'posted'


def artifact_text(path: Path, limit: int) -> str:
    with path.open('rb') as source:
        data = source.read(limit + 1)
    require(len(data) <= limit, f'{path.name} exceeds byte limit')
    return data.decode('utf-8')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifact', type=Path)
    parser.add_argument('--base-sha', required=True)
    parser.add_argument('--checked-date', required=True)
    parser.add_argument('--dry-run', action='store_true', help='render locally without GitHub API calls')
    args = parser.parse_args(argv)
    try:
        schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
        body = render_comment(artifact_text(args.artifact / 'proposal.json', MAX_BYTES),
                              artifact_text(args.artifact / 'report.md', MAX_BODY),
                              base_sha=args.base_sha, checked_date=args.checked_date, schema=schema)
        if args.dry_run and body is not None:
            print(body, end='')
        elif args.dry_run:
            print('Research report: no-sources')
        else:
            print(f'Research report: {publish(GitHub(dry_run=False), body)}')
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, KeyError, TypeError) as error:
        print(f'Research report stopped: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
