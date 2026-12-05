#!/usr/bin/env python3
"""Deterministic lifecycle for authenticated bot mirrors, never AI instructions."""
import json
import os
import re
import sys
from http.client import HTTPException
from urllib.error import HTTPError
import sync_feedback as sync

MAX_DELETION_CLOSURES = 50
LIFECYCLE_WINDOW = 45
FULL_SCAN_PENDING = 100
PREFIX = 'feedback:'
STATES = {'needs-review', 'needs-maintainer', 'pr-open', 'applied', 'source-deleted', 'awaiting-publication'}
FIX = re.compile(r'^<!-- book-feedback-fix:([1-9][0-9]*):([0-9a-f]{64}) -->\n')
SHA = re.compile(r'^[0-9a-f]{40}$')
PR_BOTS = {sync.BOT, 'maokami-pl-textbook[bot]'}


def release_commit(release):
    sync.require(isinstance(release, dict) and set(release) == {'source_commit'}, 'Invalid Pages release fields')
    source = release['source_commit']
    sync.require(isinstance(source, str) and SHA.fullmatch(source), 'Invalid public source commit')
    return source


def read_release(client):
    try:
        release, _ = client.request(sync.RELEASE)
        return release_commit(release)
    except (ValueError, OSError, HTTPException, RecursionError):
        # HTTP errors are OSErrors here. A failed Pages read cannot establish publication.
        return None


def matching_fixes(issue, snapshot, prs):
    digest = sync.fingerprint(snapshot)
    matching = []
    for pr in prs:
        marker = FIX.match(pr.get('body') or '')
        author = pr.get('user') or {}
        if (marker and int(marker[1]) == issue['number'] and marker[2] == digest
                and not pr.get('pull_request') and author.get('type') == 'Bot' and author.get('login') in PR_BOTS
                and pr.get('base', {}).get('ref') == 'main'
                and pr.get('head', {}).get('ref', '').startswith('continuous-ai/')):
            matching.append(pr)
    return matching


def classify(issue, snapshot, prs, published=frozenset()):
    if snapshot.get('deleted_at'):
        return ('needs-maintainer', False) if any(not r.get('deleted_at') for r in snapshot['replies']) else ('source-deleted', True)
    matching = matching_fixes(issue, snapshot, prs)
    merged = [p for p in matching if p.get('merged_at')]
    if merged:
        return ('applied', True) if any(p.get('merge_commit_sha') in published for p in merged) else ('awaiting-publication', False)
    if any(p.get('state') == 'open' for p in matching):
        return 'pr-open', False
    return 'needs-review', False


def published_fix(client, pr, source_commit):
    commit = pr.get('merge_commit_sha')
    if not isinstance(commit, str) or not SHA.fullmatch(commit):
        return False
    relation, _ = client.request(sync.API + '/compare/' + commit + '...' + source_commit)
    return relation.get('status') in ('ahead', 'identical')


def reconcile(client):
    issues = sync.list_issues(client)
    pending = []
    for issue in sync.mirror_index(issues).values():
        if issue.get('state') == 'open' and sync.LABEL in [l['name'] for l in issue.get('labels', [])]:
            snapshot = sync.parse_issue(issue['body'])
            if snapshot['schema_version'] == 2:
                pending.append((issue, snapshot))
    # Lifecycle only needs the numbered mirrors it can change.
    checkpoint, cursors = sync.scan_checkpoint(issues)
    windowed = bool(pending) and (checkpoint is not None or len(pending) > FULL_SCAN_PENDING)
    unscanned = 0
    if windowed:
        by_number = {snapshot['number']: (issue, snapshot) for issue, snapshot in pending}
        numbers = sync.rotating_window(by_number, cursors['lifecycle'], LIFECYCLE_WINDOW)
        reader = sync.BoundedReads(client, sync.MAX_REQUESTS - 5 * LIFECYCLE_WINDOW - 5)
        pending, sources = [], {}
        for number in numbers:
            candidate = by_number[number]
            try:
                sources.update(sync.collect_sources(reader, [candidate[1]], listed={}))
            except sync.ScanBudgetExhausted:
                break
            pending.append(candidate)
        sync.require(pending, 'Insufficient budget to read the next lifecycle source')
        unscanned = len(by_number) - len(pending)
    else:
        sources = sync.collect_sources(client, [snapshot for _, snapshot in pending], listed={})
    prs = []
    for page in range(1, 5):
        batch, _ = client.request(sync.API + f'/pulls?state=all&per_page=100&page={page}')
        prs.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError('PR scan truncated')
    plans = []
    deletions = []
    release_read = False
    source_commit = None
    release_unreadable = 0
    compare_missing = 0
    for issue, snapshot in pending:
        current = sources.get(snapshot['id'])
        if current is None or sync.fingerprint(current) != sync.fingerprint(snapshot):
            continue
        state, close = classify(issue, current, prs)
        if state == 'awaiting-publication':
            if not release_read:
                source_commit = read_release(client)
                release_read = True
            if source_commit is None:
                release_unreadable += 1
                continue
            try:
                candidates = [p for p in matching_fixes(issue, current, prs) if p.get('merged_at')]
                published = {p['merge_commit_sha'] for p in candidates if published_fix(client, p, source_commit)}
            except HTTPError as error:
                if error.code != 404:
                    raise
                compare_missing += 1
                continue
            state, close = classify(issue, current, prs, published)
        if state == 'needs-review':
            comments, _ = client.request(sync.API + f"/issues/{issue['number']}/comments?per_page=100")
            marker = '<!-- book-feedback-ai:' + current['id'] + ':' + sync.fingerprint(current) + ' -->\n'
            if any(sync.bot_issue(c) and (c.get('body') or '').startswith(marker) for c in comments):
                state = 'needs-maintainer'
        labels = [l['name'] for l in issue.get('labels', []) if not l['name'].startswith(PREFIX)]
        labels.append(PREFIX + state)
        if close or set(labels) != {l['name'] for l in issue.get('labels', [])}:
            target = deletions if state == 'source-deleted' else plans
            target.append((issue, snapshot, labels, close, state))
    deletions.sort(key=lambda plan: plan[1]['number'])
    plans.extend(deletions[:MAX_DELETION_CLOSURES])
    closing = [snapshot for _, snapshot, _, close, _ in plans if close]
    fresh_sources = sync.collect_sources(client, closing, listed={})
    sync.require(client.requests + 2 * len(plans) + int(windowed) <= sync.MAX_REQUESTS, 'Insufficient lifecycle request budget')
    summary = {'planned': len(plans), 'updated': 0, 'checkpoint_writes': 0,
               'release_unreadable': release_unreadable, 'compare_missing': compare_missing,
               'deferred_deletions': max(0, len(deletions) - MAX_DELETION_CLOSURES)}
    if windowed:
        summary['unscanned_existing'] = unscanned
    if getattr(client, 'dry_run', False):
        return summary
    for issue, snapshot, labels, close, state in plans:
        fresh = (fresh_sources if close else sources).get(snapshot['id'])
        if fresh is None or sync.fingerprint(fresh) != sync.fingerprint(snapshot):
            continue
        url = sync.API + f"/issues/{issue['number']}"
        latest, _ = client.request(url)
        if not sync.bot_issue(latest) or latest.get('state') != 'open' or sync.fingerprint(sync.parse_issue(latest['body'])) != sync.fingerprint(snapshot):
            continue
        # Preserve labels added by a human since the scan.
        labels = [l['name'] for l in latest.get('labels', []) if not l['name'].startswith(PREFIX)] + [PREFIX + state]
        update = {'labels': labels}
        if close:
            update.update(state='closed', state_reason='completed' if state == 'applied' else 'not_planned')
        client.request(url, 'PATCH', update)
        summary['updated'] += 1
    if windowed:
        summary['checkpoint_writes'] = sync.record_checkpoint(client, checkpoint, cursors, 'lifecycle', pending[-1][1]['number'])
    return summary


if __name__ == '__main__':
    sync.require(os.environ.get('GITHUB_REPOSITORY') == sync.REPOSITORY and os.environ.get('GITHUB_REF') == 'refs/heads/main', 'Trusted main only')
    sync.require(sys.argv[1:] in ([], ['--dry-run']), 'Expected optional --dry-run')
    print(json.dumps(reconcile(sync.Client(os.environ['GH_TOKEN'], dry_run=bool(sys.argv[1:])))))
