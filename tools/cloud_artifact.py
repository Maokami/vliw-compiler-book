#!/usr/bin/env python3
"""Read one inbox blob as data; propose an atomic, reviewed textbook import."""
import base64
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

import artifact_sync

ROOT = Path(__file__).resolve().parents[1]
REPO = 'Maokami/vliw-compiler-book'
INBOX = 'artifact-inbox'
SIGNAL = '.github/workflows/artifact-inbox-signal.yml'
INFRA = {'README.md', 'inbox/README.md', SIGNAL}
MAX_BYTES = 5_000_000
OUT = ROOT / 'build/cloud-artifact'
RECEIPT = '.sync/cloud-inbox.json'
BASELINE = '.sync/artifact-base.json'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class PolicyError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PolicyError(message)


def sha(value):
    require(isinstance(value, str) and re.fullmatch('[0-9a-f]{40}', value), 'Invalid Git object SHA')
    return value


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob_sha(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def api(path, data=None):
    require(os.environ.get('GITHUB_REPOSITORY', REPO) == REPO, 'This importer is scoped to its fixed repository')
    token = os.environ['GH_TOKEN']
    if path == '/pulls' and data is not None:
        token = os.environ.get('GH_PR_TOKEN', token)
    request = Request('https://api.github.com/repos/' + REPO + path,
                      data=None if data is None else json.dumps(data).encode(),
                      headers={'Authorization': 'Bearer ' + token,
                               'Accept': 'application/vnd.github+json',
                               'X-GitHub-Api-Version': '2026-03-10', 'Content-Type': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=30) as response:
        raw = response.read(8_000_001)
        require(len(raw) <= 8_000_000, 'GitHub response exceeds size limit')
        return json.loads(raw)


def ref(name):
    return sha(api('/git/ref/heads/' + name)['object']['sha'])


def input_blob(expected=None):
    """Never checkout the upload branch; verify changed-file and full tree coverage."""
    try:
        commit_sha = ref(INBOX)
    except HTTPError as error:
        if error.code == 404 and expected is None:
            return None
        raise
    if expected is not None:
        require(commit_sha == expected, 'Inbox advanced; start a new run')
    # One extra entry lets us distinguish a full infra-only list from a page prefix.
    page_size = len(INFRA) + 1
    commit = api(f'/commits/{commit_sha}?per_page={page_size}')
    require(commit['sha'] == commit_sha, 'Commit provenance mismatch')
    files = commit['files']
    if 0 < len(files) < page_size and all(item.get('filename') in INFRA for item in files):
        for item in files:
            require(item.get('previous_filename') != SIGNAL, 'Inbox signal was removed or renamed away')
            if item['filename'] == SIGNAL:
                require(item['status'] != 'removed', 'Inbox signal was removed')
                reviewed = ROOT / 'tools' / 'artifact-inbox-signal.yml'
                require(item.get('sha') == git_blob_sha(reviewed.read_bytes()),
                        'Inbox signal differs from the main review copy (tools/artifact-inbox-signal.yml)')
        return None
    require(len(files) == 1 and len(commit['parents']) == 1, 'Upload exactly one HTML file in one ordinary commit')
    file = files[0]
    name = file['filename']
    require(isinstance(name, str) and name.startswith('inbox/') and name.count('/') == 1
            and name.lower().endswith('.html') and '\\' not in name
            and not re.search(r'[\x00-\x1f\x7f]', name) and len(name.encode()) <= 255,
            'Only inbox/<filename>.html is accepted')
    require(file['status'] in ('added', 'modified') and not file.get('previous_filename'),
            'Removed, renamed, or unusual upload entries require manual handling')
    tree_sha = sha(commit['commit']['tree']['sha'])
    for component in name.split('/'):
        tree = api('/git/trees/' + tree_sha)
        require(tree['sha'] == tree_sha and not tree.get('truncated'), 'Incomplete Git tree')
        entries = [item for item in tree['tree'] if item['path'] == component]
        require(len(entries) == 1, 'Upload path is missing or ambiguous')
        entry = entries[0]
        if component == 'inbox':
            require(entry['type'] == 'tree' and entry['mode'] == '040000', 'Inbox must be a directory')
            tree_sha = sha(entry['sha'])
        else:
            require(entry['type'] == 'blob' and entry['mode'] == '100644', 'Upload must be a regular, non-executable Git blob')
    blob_sha = sha(entry['sha'])
    require(blob_sha == file['sha'] and type(entry['size']) is int and 0 < entry['size'] <= MAX_BYTES,
            'Blob identity or 5 MB size limit failed')
    blob = api('/git/blobs/' + blob_sha)
    require(blob['sha'] == blob_sha and blob['encoding'] == 'base64' and blob['size'] == entry['size'], 'Blob metadata mismatch')
    raw = base64.b64decode(re.sub(r'\s', '', blob['content']), validate=True)
    require(len(raw) == blob['size'] <= MAX_BYTES, 'Decoded blob size mismatch')
    require(git_blob_sha(raw) == blob_sha, 'Git blob checksum mismatch')
    raw.decode('utf-8')
    return {'commit': commit_sha, 'path': name, 'blob': blob_sha, 'sha256': digest(raw)}, raw


class Structure(HTMLParser):
    """Protect all markup, attributes, comments and executable text; prose is data."""
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.signature = []
        self.executable = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.signature.append(('start', tag, sorted((name, value is not None, value or '') for name, value in attrs)))
        if tag in ('script', 'style', 'textarea', 'xmp', 'plaintext', 'iframe', 'noembed', 'noscript'):
            self.executable.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.signature.append(('single', tag, sorted((name, value is not None, value or '') for name, value in attrs)))

    def handle_endtag(self, tag):
        self.signature.append(('end', tag))
        if self.executable and self.executable[-1] == tag:
            self.executable.pop()

    def handle_comment(self, text):
        self.signature.append(('comment', text))

    def handle_decl(self, text):
        self.signature.append(('declaration', text))

    def handle_pi(self, text):
        self.signature.append(('processing', text))

    def handle_data(self, text):
        if self.executable:
            self.signature.append(('protected-text', text))

    def handle_entityref(self, name):
        if self.executable:
            self.signature.append(('protected-entity', name))

    def handle_charref(self, name):
        if self.executable:
            self.signature.append(('protected-char', name))


def plan(root, raw, identity, base):
    """Pure planning except a temporary parser input; never updates course or baseline."""
    baseline = json.loads((root / BASELINE).read_text())
    require(digest(raw) == identity['sha256'], 'Input digest mismatch')
    receipt = json.loads((root / RECEIPT).read_text()) if (root / RECEIPT).is_file() else {}
    summary = {'version': 1, 'base_sha': base, 'input': identity, 'baseline_sha256': digest((root / BASELINE).read_bytes()),
               'status': 'clean', 'changed': [], 'conflicts': []}
    if receipt.get('sha256') == identity['sha256']:
        summary['status'] = 'duplicate'
        return summary, {}
    try:
        assets = re.findall(r'<(?:style|script) data-source="([^"]+)"', raw.decode('utf-8'))
        require(len(assets) == len(set(assets)), 'Duplicate exported asset')
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'incoming.html'
            source.write_bytes(raw)
            incoming = artifact_sync.extract(source)
        changes, conflicts = artifact_sync.prepare(root, baseline, incoming)
    except ValueError:
        summary['status'], summary['conflicts'] = 'conflict', ['invalid-native-export']
        return summary, review_files(summary, raw)
    # Local sync supports reviewed assets; cloud automation intentionally does not.
    for name, content in incoming['files'].items():
        if not name.endswith('.html') and baseline['files'].get(name) != content:
            conflicts.append('asset-review:' + name)
    for name, (old, new) in changes.items():
        if name.endswith('.html'):
            old_article, new_article = artifact_sync.ARTICLE.search(old), artifact_sync.ARTICLE.search(new)
            if not old_article or not new_article or Structure(old_article.group()).signature != Structure(new_article.group()).signature:
                conflicts.append('markup-review:' + name)
    summary['conflicts'] = sorted(set(conflicts))
    if conflicts:
        summary['status'] = 'conflict'
        return summary, review_files(summary, raw)
    updates = {'course/' + name: new.encode() for name, (old, new) in changes.items() if old != new}
    # A shared base is the incoming Artifact, not the merged current Git article.
    # Keep its exact extracted state even when current already contains those edits.
    if baseline != incoming:
        updates[BASELINE] = encode(incoming)
    updates[RECEIPT] = encode({'version': 1, **identity})
    updates = {name: data for name, data in updates.items() if not (root / name).is_file() or (root / name).read_bytes() != data}
    summary['changed'] = sorted(name for name in updates if name.startswith('course/'))
    return summary, updates


def review_files(summary, raw):
    prefix = '.sync/artifact-reviews/' + summary['input']['sha256'] + '/'
    return {prefix + 'incoming.html.txt': raw, prefix + 'report.json': encode(summary)}


def fingerprint(summary, updates):
    return digest(encode({'summary': summary, 'updates': {name: digest(data) for name, data in sorted(updates.items())}}))


def outputs(**values):
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as file:
            for key, value in values.items():
                file.write(f'{key}={value}\n')


def checkout(base):
    sha(base)
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() == base, 'Trusted checkout mismatch')


def review_branch(identity):
    return 'artifact-import/' + identity['sha256']


def branch_exists(name):
    try:
        ref(name)
        return True
    except HTTPError as error:
        if error.code == 404:
            return False
        raise


def stage(base):
    require(ref('main') == base, 'main advanced; start a new run')
    fetched = input_blob()
    if fetched is None:
        outputs(status='idle')
        print('No new native HTML upload in the latest inbox commit.')
        return
    identity, raw = fetched
    summary, updates = plan(ROOT, raw, identity, base)
    if summary['status'] == 'duplicate' or branch_exists(review_branch(identity)):
        outputs(status='duplicate')
        print('Input already recorded or a review branch already exists; no duplicate output created.')
        return
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'incoming.html.txt').write_bytes(raw)
    (OUT / 'input.json').write_bytes(encode(identity))
    (OUT / 'report.json').write_bytes(encode(summary))
    value = fingerprint(summary, updates)
    (OUT / 'fingerprint.txt').write_text(value + '\n')
    outputs(status=summary['status'], fingerprint=value)
    print('Prepared bounded ' + summary['status'] + ' import; review artifact contains provenance.')


def recompute(base, expected):
    identity = json.loads((OUT / 'input.json').read_text())
    require(set(identity) == {'commit', 'path', 'blob', 'sha256'}, 'Invalid input manifest')
    fetched = input_blob(sha(identity['commit']))
    require(fetched is not None and fetched[0] == identity, 'Input identity changed')
    # Ignore artifact payloads except the bounded identity. Re-read original Git data.
    summary, updates = plan(ROOT, fetched[1], identity, base)
    require(fingerprint(summary, updates) == expected, 'Candidate fingerprint mismatch')
    return summary, updates


def write_draft(base, expected):
    require(ref('main') == base, 'main advanced; start a new run')
    summary, updates = recompute(base, expected)
    require(summary['status'] in ('clean', 'conflict') and updates, 'No reviewable output')
    if summary['status'] == 'clean' and os.environ.get('CANDIDATE_PASSED') != 'true':
        summary = {**summary, 'status': 'conflict', 'conflicts': ['candidate-check-failed'], 'changed': []}
        fetched = input_blob(summary['input']['commit'])
        require(fetched is not None and fetched[0] == summary['input'], 'Input identity changed')
        updates = review_files(summary, fetched[1])
    branch = review_branch(summary['input'])
    if branch_exists(branch):
        print('Review branch already exists; no duplicate PR created.')
        return
    commit = api('/git/commits/' + base)
    require(commit['sha'] == base, 'Base commit mismatch')
    tree = []
    for name, data in sorted(updates.items()):
        blob = api('/git/blobs', {'content': base64.b64encode(data).decode(), 'encoding': 'base64'})
        tree.append({'path': name, 'mode': '100644', 'type': 'blob', 'sha': sha(blob['sha'])})
    new_tree = api('/git/trees', {'base_tree': sha(commit['tree']['sha']), 'tree': tree})
    created = api('/git/commits', {'message': 'docs: review cloud Artifact import', 'tree': sha(new_tree['sha']), 'parents': [base]})
    require(ref('main') == base and ref(INBOX) == summary['input']['commit'], 'main or inbox advanced; no branch created')
    api('/git/refs', {'ref': 'refs/heads/' + branch, 'sha': sha(created['sha'])})
    source = summary['input']
    source_url = 'https://github.com/' + REPO + '/blob/' + source['commit'] + '/' + quote(source['path'], safe='/')
    run_url = 'https://github.com/' + REPO + '/actions/runs/' + os.environ['GITHUB_RUN_ID']
    if summary['status'] == 'conflict':
        detail = ('Manual review only: this PR preserves the incoming HTML as .txt and a conflict report. '
                  'It changes no course page or shared baseline. Do not merge this report as a resolved textbook import.')
    else:
        detail = ('This draft contains a clean three-way prose import and its shared-baseline/receipt updates. '
                  'Candidate checks use trusted main scripts and no secrets/write credentials. Review the changed text and artifacts before adoption.')
    body = (f'{detail}\n\nBase: `{base}`\nInput commit: `{source["commit"]}`\n'
            f'Input SHA-256: `{source["sha256"]}`\nCandidate fingerprint: `{expected}`\n\n'
            f'Original upload: {source_url}\nCandidate/report workflow: {run_url}\n\n'
            'The GitHub App triggers Check textbook automatically. When the workflow uses GITHUB_TOKEN, '
            'a maintainer may need to select Approve workflows to run. '
            'Check ordinary CI and rendering artifacts for the exact current PR head before merging; '
            'a reviewed human push/reopen can also trigger that check. No automatic approval, merge or publication is performed. '
            'Human merge uses the existing main CI -> exact-source content publication path.')
    pr = api('/pulls', {'title': '[Artifact inbox] ' + summary['status'] + ' review ' + source['sha256'][:12],
                        'head': branch, 'base': 'main', 'draft': True, 'body': body})
    print('Created review draft PR: ' + pr['html_url'])



def render():
    pages = json.loads((OUT / 'checked-pages.json').read_text())
    require(isinstance(pages, list) and len(pages) <= 30 and all(isinstance(name, str) and name.startswith('course/')
            and artifact_sync.PAGE.fullmatch(name[7:]) and name[7:] not in artifact_sync.RETIRED_PAGES for name in pages),
            'Invalid checked page list')
    subprocess.run(['node', str(ROOT / 'tools/cloud_render.mjs')], input=json.dumps(pages), text=True, check=True, cwd=ROOT, timeout=600)


def main():
    base = os.environ['BASE_SHA']
    checkout(base)
    command = sys.argv[1]
    if command == 'stage':
        stage(base)
    elif command == 'render':
        render()
    elif command in ('apply', 'draft'):
        expected = os.environ['EXPECTED_FINGERPRINT']
        require(re.fullmatch('[0-9a-f]{64}', expected), 'Invalid candidate fingerprint')
        if command == 'draft':
            write_draft(base, expected)
        else:
            summary, updates = recompute(base, expected)
            require(summary['status'] == 'clean', 'Only clean, protected prose candidates may be checked')
            for name, data in updates.items():
                target = ROOT / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            (OUT / 'checked-pages.json').write_bytes(encode(summary['changed']))
            outputs(changed_pages=','.join(summary['changed']))
    else:
        raise ValueError('Unknown command')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, HTTPError, UnicodeError) as error:
        # No input HTML, tokens, API headers or response bodies in logs.
        reason = str(error) if isinstance(error, PolicyError) else type(error).__name__
        print('Cloud Artifact import stopped: ' + reason, file=sys.stderr)
        sys.exit(1)
