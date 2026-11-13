#!/usr/bin/env python3
"""Bounded data-only proposals; never execute AI output or PR code here."""
import base64
import datetime as dt
import difflib
import hashlib
import html
from html.parser import HTMLParser
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/continuous-ai'
SCHEMA = ROOT / '.github/continuous-ai/schema.json'
MAX_BYTES = 32000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def schema_check(value, schema):
    kind = schema['type']
    types = {'object': dict, 'array': list, 'string': str, 'integer': int}
    require(type(value) is types[kind], f'Expected {kind}')
    if 'const' in schema:
        require(value == schema['const'], 'Invalid schema version')
    if 'enum' in schema:
        require(value in schema['enum'], 'Invalid enum value')
    if kind == 'object':
        require(set(value) == set(schema['required']), 'Missing or extra output fields')
        for key, item in value.items():
            schema_check(item, schema['properties'][key])
    elif kind in ('array', 'string'):
        require(len(value) <= schema.get('maxItems', schema.get('maxLength', MAX_BYTES)), 'Output exceeds limit')
        require(len(value) >= schema.get('minLength', 0), 'Empty output field')
        if kind == 'array':
            for item in value:
                schema_check(item, schema['items'])
        elif 'pattern' in schema:
            require(re.fullmatch(schema['pattern'], value) is not None, 'Invalid output format')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON field')
        result[key] = value
    return result


def load_json(raw):
    require(len(raw.encode('utf-8')) <= MAX_BYTES, 'Output exceeds byte limit')
    return json.loads(raw, object_pairs_hook=unique_object,
                      parse_constant=lambda _: require(False, 'Non-finite JSON value'))


def request_from_env():
    mode = os.environ.get('MODE', 'research')
    chapter = os.environ.get('CHAPTER', '')
    task = os.environ.get('TASK', '').strip()
    base = os.environ['BASE_SHA']
    require(mode in ('research', 'edit', 'organize'), 'Unknown task mode')
    require(re.fullmatch('[0-9a-f]{40}', base), 'Invalid base SHA')
    require(0 < len(task) <= 1000, 'Task must be 1..1000 characters')
    if mode == 'edit':
        require(re.fullmatch(r'course/ch(?:0[1-9]|1[01])-[a-z]+\.html', chapter), 'Choose one textbook chapter')
        target = ROOT / chapter
        require(target.is_file() and not target.is_symlink(), 'Chapter must be a regular existing file')
    else:
        chapter = ''
    return {'mode': mode, 'chapter': chapter, 'task': task, 'base_sha': base,
            'checked_date': os.environ.get('CHECKED_DATE') or dt.datetime.now(dt.timezone.utc).date().isoformat()}


def github(path, data=None):
    repo = os.environ['GITHUB_REPOSITORY']
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo), 'Invalid repository')
    req = Request('https://api.github.com/repos/' + repo + path,
                  data=None if data is None else json.dumps(data).encode(),
                  headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                           'Accept': 'application/vnd.github+json',
                           'X-GitHub-Api-Version': '2022-11-28',
                           'Content-Type': 'application/json'})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def require_current_main(base):
    require(github('/git/ref/heads/main')['object']['sha'] == base,
            'main advanced since this run began; start a new run')


def prepare(request):
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() == request['base_sha'],
            'Checkout does not match trusted workflow SHA')
    require_current_main(request['base_sha'])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'request.json').write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n')
    if request['mode'] == 'organize':
        snapshot = []
        for pr in github('/pulls?state=open&per_page=25&sort=updated&direction=desc'):
            files = github(f"/pulls/{pr['number']}/files?per_page=50")
            snapshot.append({key: pr.get(key) for key in ('number', 'title', 'html_url', 'updated_at', 'draft')})
            snapshot[-1].update({'body': (pr.get('body') or '')[:2000],
                                 'head_sha': pr['head']['sha'], 'base_sha': pr['base']['sha'],
                                 'files': [item['filename'] for item in files],
                                 'files_may_be_truncated': len(files) == 50})
        (OUT / 'pr-snapshot.json').write_text(json.dumps({'limit': 25, 'prs': snapshot}, ensure_ascii=False, indent=2) + '\n')
    outputs(schema=json.dumps(json.loads(SCHEMA.read_text()), separators=(',', ':')),
            base_sha=request['base_sha'], checked_date=request['checked_date'])


def validate_result(result, request):
    schema_check(result, json.loads(SCHEMA.read_text()))
    require(result['mode'] == request['mode'] and result['base_sha'] == request['base_sha'], 'Proposal provenance mismatch')
    require(request['mode'] == 'edit' or not result['edits'], 'Only edit mode can propose changes')
    for source in result['sources']:
        url = urlsplit(source['url'])
        require(url.scheme == 'https' and url.hostname and '.' in url.hostname
                and not url.username and not url.password and url.port in (None, 443)
                and not re.search(r'\s', source['url']), 'Source must have a public HTTPS URL')
        try:
            address = ipaddress.ip_address(url.hostname)
        except ValueError:
            address = None
        require(address is None or address.is_global, 'Private source URL')
        require(source['checked_date'] == request['checked_date'], 'Source checked date must equal run date (UTC)')
        date = source['publication_date']
        require(date == '' or re.fullmatch(r'\d{4}(?:-\d{2}-\d{2})?', date), 'Invalid publication date')
        if len(date) == 10:
            dt.date.fromisoformat(date)
    return result


class ProseNodes(HTMLParser):
    """Offsets of data nodes inside book articles, excluding executable/code data."""
    VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}
    BLOCKED = {'script', 'style', 'pre', 'code', 'kbd', 'samp', 'svg', 'math', 'textarea', 'title', 'template', 'noscript', 'iframe', 'noembed', 'noframes', 'xmp', 'plaintext'}

    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.lines = [0] + [match.end() for match in re.finditer('\n', text)]
        self.stack = []
        self.ranges = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            classes = dict(attrs).get('class', '').split()
            self.stack.append((tag, tag == 'article' and {'content', 'book'} <= set(classes)))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if any(book for _, book in self.stack) and not any(tag in self.BLOCKED for tag, _ in self.stack):
            line, column = self.getpos()
            start = self.lines[line - 1] + column
            self.ranges.append((start, start + len(data)))


def candidate(result, request):
    if not result['edits']:
        return None
    original = (ROOT / request['chapter']).read_text()
    ranges = ProseNodes(original).ranges
    replacements = []
    for edit in result['edits']:
        before, after = edit['before'], edit['after']
        require(before != after and before.strip() and after.strip(), 'Replacement must change nonempty prose')
        require(not re.search('[<>]', before + after), 'Markup changes are prohibited')
        require(re.findall(r'\d+(?:[.,]\d+)*', before) == re.findall(r'\d+(?:[.,]\d+)*', after),
                'Numeric tokens must remain unchanged')
        require(original.count(before) == 1, 'Quote must occur exactly once')
        start = original.index(before)
        end = start + len(before)
        require(any(lo <= start and end <= hi for lo, hi in ranges), 'Quote must be within one safe prose text node')
        require(not any(start < hi and lo < end for lo, hi, _ in replacements), 'Overlapping quotes')
        replacements.append((start, end, html.escape(after, quote=False)))
    updated = original
    for start, end, after in sorted(replacements, reverse=True):
        updated = updated[:start] + after + updated[end:]
    patch = ''.join(difflib.unified_diff(original.splitlines(True), updated.splitlines(True),
                                       fromfile='a/' + request['chapter'], tofile='b/' + request['chapter']))
    require(sum(line.startswith(('+', '-')) for line in patch.splitlines()) <= 82, 'Patch exceeds 80 changed lines')
    require(sum(len(edit['before'].encode()) + len(edit['after'].encode()) for edit in result['edits']) <= 12000,
            'Patch exceeds 12 KB replacement budget')
    return updated, patch


def fingerprint(result):
    return hashlib.sha256(json.dumps(result, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def fenced(text):
    # Render model text as inert text, including markdown images, HTML and mentions.
    fence = '~' * max(4, 1 + max((len(x) for x in re.findall(r'~+', text)), default=0))
    return fence + '\n' + text.replace('@', '@\u200b') + '\n' + fence


def report(result, request):
    sources = '\n'.join(f"- {s['evidence']}; publication={s['publication_date'] or 'unknown'}; checked={s['checked_date']}: {s['url']}\n{fenced(s['title'] + ': ' + s['claim'])}" for s in result['sources'])
    return (f"# Continuous AI {request['mode']} proposal\n\nBase: `{request['base_sha']}`\n"
            f"Proposal SHA-256: `{fingerprint(result)}`\n\n"
            f"{fenced(result['title'] + chr(10) + result['summary'])}\n\n{sources}\n\n"
            'AI output requires human verification. Source labels are model-reported, not independently certified.\n')


def outputs(**values):
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            for key, value in values.items():
                output.write(f'{key}={value}\n')


def draft(result, request, proposed):
    require(proposed is not None, 'No changes to publish')
    require(fingerprint(result) == os.environ['CHECKED_PROPOSAL_SHA'], 'Candidate check fingerprint mismatch')
    require_current_main(request['base_sha'])
    run = os.environ['GITHUB_RUN_ID']
    require(re.fullmatch(r'\d+', run), 'Invalid run ID')
    branch = 'continuous-ai/' + run
    try:
        github('/git/ref/heads/' + branch)
    except HTTPError as error:
        if error.code != 404:
            raise
    else:
        raise ValueError('This run already has a branch; inspect it instead of creating a duplicate')
    commit = github('/git/commits/' + request['base_sha'])
    blob = github('/git/blobs', {'content': base64.b64encode(proposed[0].encode()).decode(), 'encoding': 'base64'})
    tree = github('/git/trees', {'base_tree': commit['tree']['sha'], 'tree': [
        {'path': request['chapter'], 'mode': '100644', 'type': 'blob', 'sha': blob['sha']}]})
    new_commit = github('/git/commits', {'message': 'docs: propose bounded chapter prose clarification',
                                       'tree': tree['sha'], 'parents': [request['base_sha']]})
    require_current_main(request['base_sha'])
    github('/git/refs', {'ref': 'refs/heads/' + branch, 'sha': new_commit['sha']})
    repo = os.environ['GITHUB_REPOSITORY']
    run_url = f'https://github.com/{repo}/actions/runs/{run}'
    body = (report(result, request) + f'\nCandidate build/tests and desktop/mobile screenshots: {run_url}\n\n'
            'The secret-free candidate job checked this base + proposal fingerprint before PR creation. '
            'This is not an ordinary exact-PR-head CI result. GITHUB_TOKEN-created PRs do not trigger ordinary PR CI. '
            'Before merge, a human must trigger Check textbook by closing/reopening this PR or pushing a reviewed commit, '
            'then check the current head SHA and rendering artifacts. Keep this PR draft until review is complete. '
            'No approval, merge, or publication was performed by this workflow.\n')
    pr = github('/pulls', {'title': '[Continuous AI] ' + request['chapter'] + ' prose proposal',
                          'head': branch, 'base': 'main', 'draft': True, 'body': body})
    print('Created draft PR:', pr['html_url'])


def main():
    command = sys.argv[1]
    request = request_from_env()
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() == request['base_sha'],
            'Checkout does not match trusted workflow SHA')
    if command == 'prepare':
        prepare(request)
        return
    raw = os.environ['AI_RESULT'] if command == 'capture' else (OUT / 'proposal.json').read_text()
    result = validate_result(load_json(raw), request)
    proposed = candidate(result, request)
    OUT.mkdir(parents=True, exist_ok=True)
    if command == 'capture':
        (OUT / 'proposal.json').write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')))
        (OUT / 'report.md').write_text(report(result, request))
        if proposed:
            (OUT / 'proposal.patch').write_text(proposed[1])
    elif command == 'apply':
        if proposed:
            (ROOT / request['chapter']).write_text(proposed[0])
        outputs(proposal_sha=fingerprint(result), has_edits=str(proposed is not None).lower())
    elif command == 'draft':
        draft(result, request, proposed)
    else:
        raise ValueError('Unknown command')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, HTTPError) as error:
        # Do not print output payloads, request headers, tokens, or API response bodies.
        print(f'Continuous AI stopped: {error}', file=sys.stderr)
        sys.exit(1)
