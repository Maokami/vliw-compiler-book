"""Explicit maintainer completion of a reviewed reader opinion; never an AI job.

Records must already be committed on current main. Verify the live fingerprint,
Git ancestry and reviewed article hashes at the served Pages release before closing.
This writes GitHub issue metadata only, never public reader records or replies.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from feedback_lifecycle import SHA, release_commit
import sync_feedback as sync

ROOT = Path(__file__).resolve().parents[1]
RECORDS = 'docs/feedback-resolutions.json'
HASH = re.compile(r'^[0-9a-f]{64}$')
PAGE = re.compile(r'^(?:index|ch[0-9]{2}-[a-z-]+|ap[A-Z]-[a-z-]+|glossary|cheatsheet)\.html$')


def git(*args, stderr=None):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True, stderr=stderr).strip()


def ancestor(base, head):
    return subprocess.run(['git','merge-base','--is-ancestor',base,head], cwd=ROOT, capture_output=True).returncode == 0


def article_hash(html):
    article = re.search(r'<article\b[^>]*>[\s\S]*?</article>', html)
    sync.require(article is not None, 'Missing reviewed article')
    return hashlib.sha256(article[0].encode()).hexdigest()


def validate(record):
    sync.require(isinstance(record, dict) and set(record) == {'issue','fingerprint','applied_commit','reviewed_commit','pages','summary'}, 'Invalid resolution fields')
    sync.require(type(record['issue']) is int and record['issue'] > 0, 'Invalid issue')
    sync.require(isinstance(record['fingerprint'], str) and HASH.fullmatch(record['fingerprint']), 'Invalid fingerprint')
    for key in ('applied_commit','reviewed_commit'):
        sync.require(isinstance(record[key], str) and SHA.fullmatch(record[key]), 'Invalid commit')
    sync.require(isinstance(record['summary'], str) and 0 < len(record['summary']) <= 600, 'Invalid reviewed summary')
    pages = record['pages']
    sync.require(isinstance(pages, dict) and 1 <= len(pages) <= 5 and all(PAGE.fullmatch(p) and isinstance(h,str) and HASH.fullmatch(h) for p,h in pages.items()), 'Invalid reviewed pages')


def verify(record, snapshot, published, local_articles, published_articles, is_ancestor):
    validate(record)
    sync.require(not snapshot.get('deleted_at'), 'Deleted source needs separate maintainer review; replies are preserved')
    sync.require(sync.fingerprint(snapshot) == record['fingerprint'], 'Feedback changed; review the new fingerprint')
    source = release_commit(published)
    sync.require(is_ancestor(record['applied_commit'],record['reviewed_commit']), 'Applied commit is outside reviewed history')
    sync.require(is_ancestor(record['reviewed_commit'],source), 'Git change is not yet in the published edition')
    for page, digest in record['pages'].items():
        sync.require(article_hash(local_articles[page]) == digest, 'Reviewed Git article changed')
        sync.require(article_hash(published_articles[page]) == digest, 'Article at the published commit differs from the reviewed hash')


def complete(client, record, identity, apply=False):
    validate(record)
    sync.require(identity.get('type') == 'User', 'Only an authenticated human maintainer can use this command')
    permission, _ = client.request(sync.API + '/collaborators/' + identity['login'] + '/permission')
    sync.require(permission.get('permission') in ('admin','maintain','write'), 'Maintainer permission required')
    issue_url = sync.API + '/issues/' + str(record['issue'])
    issue, _ = client.request(issue_url)
    sync.require(sync.bot_issue(issue) and sync.MARKER.search(issue.get('body') or ''), 'Only verified feedback mirrors can be completed')
    if issue['state'] != 'open':
        return {'issue':record['issue'],'state':'already-closed','changed':False}
    sync.require(sync.LABEL in [l['name'] for l in issue.get('labels',[])], 'Feedback mirror was opted out by a maintainer')
    main_commit, _ = client.request(sync.API + '/commits/main')
    sync.require(main_commit.get('sha') == git('rev-parse','HEAD'), 'Use the current remote main, not a stale checkout')
    touched = set(git('diff-tree','--no-commit-id','--name-only','-r',record['applied_commit']).splitlines())
    sync.require(all('course/'+p in touched for p in record['pages']), 'Applied commit does not change the reviewed pages')
    mirrored = sync.parse_issue(issue['body'])
    sync.require(mirrored['schema_version'] == 2, 'Archived Sites mirror has no live public source')
    snapshots = sync.public_sources(client, [mirrored])
    snapshot = snapshots[mirrored['id']]
    sync.require(sync.fingerprint(mirrored) == sync.fingerprint(snapshot), 'Mirror is stale; sync before review')
    published, _ = client.request(sync.RELEASE)
    source = release_commit(published)
    local = {p:git('show',record['reviewed_commit']+':course/'+p) for p in record['pages']}
    published_articles = {}
    for page in record['pages']:
        try:
            published_articles[page] = git('show', source + ':course/' + page, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            sync.require(False, f'Published article {page} is unavailable. Fetch current main and verify the reviewed page exists in the published commit.')
    verify(record,snapshot,published,local,published_articles,ancestor)
    if not apply:
        return {'issue':record['issue'],'state':'verified-published','changed':False,'published_commit':source}
    # Recheck all mutable evidence immediately before writing, not an old AI report.
    current = sync.public_sources(client, [mirrored])[snapshot['id']]
    sync.require(sync.fingerprint(current) == record['fingerprint'], 'Feedback changed during review')
    sync.require(client.request(sync.RELEASE)[0] == published, 'Publication changed during review')
    latest, _ = client.request(issue_url)
    sync.require(sync.bot_issue(latest) and sync.fingerprint(sync.parse_issue(latest['body'])) == record['fingerprint'], 'Mirror changed during review')
    if latest['state'] != 'open':
        return {'issue':record['issue'],'state':'already-closed','changed':False}
    labels=[l['name'] for l in latest.get('labels',[]) if not l['name'].startswith('feedback:')]+['feedback:applied']
    body=('Maintainer-reviewed resolution for fingerprint `'+record['fingerprint']+'`.\n\n'+record['summary']+'\n\n'
          'Applied source: https://github.com/'+sync.REPOSITORY+'/commit/'+record['applied_commit']+'\n'
          'Reviewed source: https://github.com/'+sync.REPOSITORY+'/commit/'+record['reviewed_commit']+'\n'
          'Verified public edition: '+sync.PAGES+'/course/'+next(iter(record['pages']))+' (source_commit '+source+')'+'\n\n'
          'This closes the GitHub review item. Public reader notes and replies are retained. Changed feedback requires a new review.')
    client.request(issue_url+'/comments','POST',{'body':body})
    client.request(issue_url,'PATCH',{'labels':labels,'state':'closed','state_reason':'completed'})
    return {'issue':record['issue'],'state':'applied','changed':True,'published_commit':source}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--issue',required=True,type=int);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    sync.require(git('rev-parse','HEAD') == git('rev-parse','origin/main'), 'Refresh and use current trusted main')
    sync.require(not git('status','--porcelain','--',RECORDS), 'Commit the reviewed record before using it')
    data=json.loads(git('show','HEAD:'+RECORDS));sync.require(data.get('schema_version') == 1, 'Invalid resolution registry')
    records=[r for r in data['resolutions'] if r['issue'] == args.issue];sync.require(len(records)==1,'Exactly one current reviewed record is required')
    identity=json.loads(subprocess.check_output(['gh','api','user'],text=True))
    token=os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or subprocess.check_output(['gh','auth','token'],text=True).strip()
    try:
        result = complete(sync.Client(token), records[0], identity, args.apply)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(json.dumps(result))
if __name__=='__main__':main()
