"""Dispatch Pages publication when the checked main revision is missing."""

import argparse
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from typing import Any
from urllib.request import urlopen

RELEASE_URL = 'https://maokami.github.io/vliw-compiler-book-public/release.json'
MIN_COMMIT_AGE = timedelta(minutes=10)
ACTIVE_RUN_STATUSES = ('requested', 'queued', 'pending', 'waiting', 'in_progress')


def github_api(path: str, *, dispatch: bool = False) -> Any:
    # gh uses GH_TOKEN in Actions and also supports a local gh login for dry runs.
    command = ['gh', 'api', path]
    if dispatch:
        command += ['--method', 'POST', '--raw-field', 'ref=main']
    result = subprocess.run(command, check=False, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    if not dispatch:
        return json.loads(result.stdout)


def read_release() -> str:
    with urlopen(RELEASE_URL, timeout=10) as response:
        release = json.load(response)
    sha = release.get('source_commit') if isinstance(release, dict) else None
    if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('release.json has no valid source_commit')
    return sha


def check_status(repo: str, sha: str) -> str:
    runs = github_api(
        f'repos/{repo}/actions/workflows/check.yml/runs'
        f'?branch=main&event=push&head_sha={sha}&per_page=1'
    )['workflow_runs']
    if not runs:
        return 'missing'
    run = runs[0]
    if (run['head_sha'], run['head_branch'], run['event']) != (sha, 'main', 'push'):
        return 'mismatch'
    if run['status'] != 'completed':
        return 'in_progress'
    return run['conclusion'] or 'unknown'


def decide(
    published_sha: str, main_sha: str, check: str, age: timedelta, publication_active: bool,
) -> str:
    if published_sha == main_sha:
        return 'already_published'
    if check != 'success':
        return f'check_{check}'
    if age < MIN_COMMIT_AGE:
        return 'commit_too_recent'
    if publication_active:
        return 'publication_active'
    return 'publication_missing'


def reconcile(repo: str, dry_run: bool) -> dict[str, str]:
    try:
        published_sha = read_release()
    except (HTTPException, OSError, ValueError) as error:
        return {'decision': 'skip', 'reason': 'release_unavailable', 'detail': str(error)}

    commit = github_api(f'repos/{repo}/commits/main')
    main_sha = commit['sha']
    result = {'decision': 'skip', 'published_sha': published_sha, 'main_sha': main_sha}
    check = check_status(repo, main_sha) if published_sha != main_sha else 'unchecked'
    committed_at = datetime.fromisoformat(commit['commit']['committer']['date'].replace('Z', '+00:00'))
    age = datetime.now(timezone.utc) - committed_at
    reason = decide(published_sha, main_sha, check, age, False)

    if reason == 'publication_missing':
        workflow = f'repos/{repo}/actions/workflows/publish-pages.yml'
        publication_active = any(
            github_api(f'{workflow}/runs?status={status}&per_page=1')['workflow_runs']
            for status in ACTIVE_RUN_STATUSES
        )
        reason = decide(published_sha, main_sha, check, age, publication_active)
        if reason == 'publication_missing':
            if dry_run:
                result['decision'] = 'plan'
            else:
                github_api(f'{workflow}/dispatches', dispatch=True)
                result['decision'] = 'dispatch'

    return dict(result, reason=reason)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default=os.environ.get('GITHUB_REPOSITORY'))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true')
    mode.add_argument('--check-sha', help='Print the main push Check status for this source SHA')
    args = parser.parse_args(argv)
    if not args.repo:
        parser.error('--repo or GITHUB_REPOSITORY is required')

    try:
        if args.check_sha is not None:
            print(check_status(args.repo, args.check_sha))
        else:
            print(json.dumps(reconcile(args.repo, args.dry_run)))
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'decision': 'error', 'reason': 'github_api_error', 'detail': str(error)}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
