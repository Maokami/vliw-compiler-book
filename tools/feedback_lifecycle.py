#!/usr/bin/env python3
"""Deterministic lifecycle for authenticated bot mirrors, never AI instructions."""
import json
import os
import re
import sync_feedback as sync

PREFIX = 'feedback:'
STATES = {'needs-review', 'needs-maintainer', 'pr-open', 'applied', 'source-deleted'}
FIX = re.compile(r'^<!-- book-feedback-fix:([1-9][0-9]*):([0-9a-f]{64}) -->\n')


def classify(issue, snapshot, prs):
    if snapshot.get('deleted_at'):
        # Deleted roots may still contain other readers' live replies.
        return ('needs-maintainer', False) if any(not r.get('deleted_at') for r in snapshot['replies']) else ('source-deleted', True)
    digest = sync.fingerprint(snapshot)
    matching = []
    for pr in prs:
        marker = FIX.match(pr.get('body') or '')
        if (marker and int(marker[1]) == issue['number'] and marker[2] == digest
                and sync.bot_issue(pr) and pr.get('base', {}).get('ref') == 'main'
                and pr.get('head', {}).get('ref', '').startswith('continuous-ai/')):
            matching.append(pr)
    if any(p.get('merged_at') for p in matching):
        return 'applied', True
    if any(p.get('state') == 'open' for p in matching):
        return 'pr-open', False
    return 'needs-review', False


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
        if not sync.bot_issue(issue) or issue.get('state') != 'open' or not sync.MARKER.search(issue.get('body') or ''):
            continue
        snapshot = sync.parse_issue(issue['body'])
        current = sources.get(snapshot['id'])
        if current is None or sync.fingerprint(current) != sync.fingerprint(snapshot):
            continue
        state, close = classify(issue, current, prs)
        if state == 'needs-review':
            comments, _ = client.request(sync.API + f"/issues/{issue['number']}/comments?per_page=100")
            marker = '<!-- book-feedback-ai:' + current['id'] + ':' + sync.fingerprint(current) + ' -->\n'
            if any(sync.bot_issue(c) and (c.get('body') or '').startswith(marker) for c in comments):
                state = 'needs-maintainer'
        labels = [l['name'] for l in issue.get('labels', []) if not l['name'].startswith(PREFIX)]
        labels.append(PREFIX + state)
        if close or set(labels) != {l['name'] for l in issue.get('labels', [])}:
            plans.append((issue, snapshot, labels, close, state))
    for issue, snapshot, labels, close, state in plans:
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
