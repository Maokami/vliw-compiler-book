#!/usr/bin/env python3
"""Deterministic lifecycle for authenticated bot mirrors, never AI instructions."""
import base64
import json
import os
import re
from urllib.parse import urlencode
import sync_feedback as sync

PREFIX = 'feedback:'
STATES = {'needs-review', 'needs-maintainer', 'pr-open', 'applied', 'source-deleted', 'awaiting-publication'}
FIX = re.compile(r'^<!-- book-feedback-fix:([1-9][0-9]*):([0-9a-f]{64}) -->\n')


def matching_fixes(issue, snapshot, prs):
    digest = sync.fingerprint(snapshot)
    matching = []
    for pr in prs:
        marker = FIX.match(pr.get('body') or '')
        if (marker and int(marker[1]) == issue['number'] and marker[2] == digest
                and sync.bot_issue(pr) and pr.get('base', {}).get('ref') == 'main'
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


def published_fix(client, pr, page):
    """A merged bot PR alone is Git evidence, not a successful public publication."""
    from resolve_feedback import STATUS, VERSION, SHA, PAGE, article_hash
    commit = pr.get('merge_commit_sha', '')
    if not SHA.fullmatch(commit) or not PAGE.fullmatch(page):
        return False
    status, _ = client.request(STATUS)
    current = status.get('source_commit', '')
    if not SHA.fullmatch(current):
        return False
    relation, _ = client.request(sync.API + '/compare/' + commit + '...' + current)
    if relation.get('status') not in ('ahead','identical'):
        return False
    source, _ = client.request(sync.API + '/contents/course/' + page + '?ref=' + commit)
    if source.get('encoding') != 'base64':
        return False
    text = base64.b64decode(source['content']).decode()
    public, _ = client.request(VERSION + '?' + urlencode({'page':page,'version':current}))
    return public.get('source_commit') == current and article_hash(text) == article_hash(public['article']) and client.request(STATUS)[0] == status


def reconcile(client):
    # Fetch live export first; an old tombstone in GitHub alone cannot close anything.
    sources = {s['id']: s for s in sync.fetch_snapshots(client)}
    issues = sync.list_issues(client)
    prs = []
    for page in range(1, 5):
        batch, _ = client.request(sync.API + f'/pulls?state=all&per_page=100&page={page}')
        prs.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError('PR scan truncated')
    plans = []
    for issue in issues:
        if not sync.bot_issue(issue) or sync.LABEL not in [l['name'] for l in issue.get('labels',[])] or issue.get('state') != 'open' or not sync.MARKER.search(issue.get('body') or ''):
            continue
        snapshot = sync.parse_issue(issue['body'])
        current = sources.get(snapshot['id'])
        if current is None or sync.fingerprint(current) != sync.fingerprint(snapshot):
            continue
        state, close = classify(issue, current, prs)
        if state == 'awaiting-publication':
            candidates = [p for p in matching_fixes(issue,current,prs) if p.get('merged_at')]
            published = {p['merge_commit_sha'] for p in candidates if published_fix(client,p,current['page'])}
            state, close = classify(issue,current,prs,published)
        if state == 'needs-review':
            comments, _ = client.request(sync.API + f"/issues/{issue['number']}/comments?per_page=100")
            marker = '<!-- book-feedback-ai:' + current['id'] + ':' + sync.fingerprint(current) + ' -->\n'
            if any(sync.bot_issue(c) and (c.get('body') or '').startswith(marker) for c in comments):
                state = 'needs-maintainer'
        labels = [l['name'] for l in issue.get('labels', []) if not l['name'].startswith(PREFIX)]
        labels.append(PREFIX + state)
        if close or set(labels) != {l['name'] for l in issue.get('labels', [])}:
            plans.append((issue, snapshot, labels, close, state))
    fresh_sources = {s['id']:s for s in sync.fetch_snapshots(client)} if any(p[3] for p in plans) else sources
    for issue, snapshot, labels, close, state in plans:
        fresh = fresh_sources.get(snapshot['id'])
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
    return {'planned': len(plans)}


if __name__ == '__main__':
    sync.require(os.environ.get('GITHUB_REPOSITORY') == sync.REPOSITORY and os.environ.get('GITHUB_REF') == 'refs/heads/main', 'Trusted main only')
    print(json.dumps(reconcile(sync.Client(os.environ['GH_TOKEN']))))
