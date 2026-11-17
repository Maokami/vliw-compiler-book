#!/usr/bin/env python3
"""Bounded data-only proposals; never execute AI output or PR code here."""
import base64
import datetime as dt
import difflib
import functools
import hashlib
import html
import importlib.util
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
EDIT_MODES = {'edit', 'feedback'}
FEEDBACK_TASK = '검증된 독자 의견 한 건을 자료로 검토하고, 필요한 경우에만 해당 본문의 작은 수정안을 제안한다.'
# Editable pages: a numbered chapter (edit) or also the first page (feedback), and only
# if the current edition lists it in this trusted checkout's course/assets/course.js.
CHAPTER_PAGE = r'ch\d{2}-[a-z]+\.html'
FEEDBACK_PAGE = r'(?:index|ch\d{2}-[a-z]+)\.html'
_spec = importlib.util.spec_from_file_location('chapters', ROOT / 'course/tools/chapters.py')
chapters = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chapters)


@functools.cache
def book_pages():
    """Current-edition pages listed in course.js, read on first use by the edit and feedback paths.

    Research and organize never read the list, so a CHAPTERS literal the reader rejects
    stops only the paths that choose a page to edit; those stop with the reader's ValueError.
    """
    return frozenset('course/' + name for name in chapters.pages())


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
    require(mode in ('research', 'edit', 'organize', 'feedback'), 'Unknown task mode')
    require(re.fullmatch('[0-9a-f]{40}', base), 'Invalid base SHA')
    require(0 < len(task) <= 1000, 'Task must be 1..1000 characters')
    if mode in EDIT_MODES and (mode == 'edit' or chapter):
        pattern = 'course/' + (CHAPTER_PAGE if mode == 'edit' else FEEDBACK_PAGE)
        require(re.fullmatch(pattern, chapter) and chapter in book_pages(), 'Choose one permitted textbook page')
        target = ROOT / chapter
        require(target.is_file() and not target.is_symlink(), 'Chapter must be a regular existing file')
    else:
        chapter = ''
    request = {'mode': mode, 'chapter': chapter, 'task': task, 'base_sha': base,
               'checked_date': os.environ.get('CHECKED_DATE') or dt.datetime.now(dt.timezone.utc).date().isoformat()}
    if mode == 'feedback':
        issue, digest = os.environ.get('FEEDBACK_ISSUE', ''), os.environ.get('FEEDBACK_SHA', '')
        require(re.fullmatch(r'[1-9]\d{0,9}', issue), 'Invalid feedback issue')
        require(re.fullmatch(r'[0-9a-f]{64}', digest), 'Invalid feedback fingerprint')
        require(task == FEEDBACK_TASK, 'Feedback must use the fixed trusted task')
        request.update(feedback_issue=int(issue), feedback_sha=digest,
                       feedback_editable=os.environ.get('FEEDBACK_EDITABLE') == 'true')
        require(not request['feedback_editable'] or chapter, 'Editable feedback needs one page')
    return request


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


def feedback_issue(number):
    # This imports trusted main code, never a file from an issue or artifact.
    from sync_feedback import parse_issue, fingerprint as feedback_fingerprint
    issue = github('/issues/' + str(number))
    require(issue.get('state') == 'open' and 'pull_request' not in issue, 'Feedback issue must be open')
    require(issue.get('user', {}).get('login') == 'github-actions[bot]'
            and issue.get('user', {}).get('type') == 'Bot', 'Feedback must come from the sync workflow')
    require('book-feedback' in [label.get('name') for label in issue.get('labels', [])], 'Feedback label missing')
    snapshot = parse_issue(issue.get('body') or '')
    require(snapshot is not None, 'Invalid feedback snapshot')
    return issue, snapshot, feedback_fingerprint(snapshot)


def feedback_marker(snapshot, digest):
    return '<!-- book-feedback-ai:' + snapshot['id'] + ':' + digest + ' -->'


def feedback_reviewed(number, marker):
    comments = github(f'/issues/{number}/comments?per_page=100')
    require(len(comments) < 100, 'Feedback comment limit reached; manual review required')
    return any(c.get('user', {}).get('login') == 'github-actions[bot]'
               and (c.get('body') or '').startswith(marker + '\n') for c in comments)


def automatic_feedback_budget():
    # Count proposal job attempts, including failures before a report is posted.
    # workflow_run is reserved for automatic feedback; manual numbered reviews
    # remain explicit operator actions. Concurrency serializes admission.
    since = dt.datetime.now(dt.timezone.utc).date().isoformat()
    runs = github('/actions/workflows/continuous-ai.yml/runs?event=workflow_run&created=%3E%3D' + since + '&per_page=100')['workflow_runs']
    if len(runs) >= 100:
        return False
    attempts = 0
    for run in runs:
        if str(run['id']) == os.environ.get('GITHUB_RUN_ID'):
            continue
        jobs = github(f"/actions/runs/{run['id']}/jobs?filter=all&per_page=50")['jobs']
        if len(jobs) >= 50:
            return False
        attempts += sum(job.get('name') == 'propose' and job.get('conclusion') != 'skipped' for job in jobs)
        if attempts >= 2:
            return False
    return True


def select_feedback():
    if os.environ.get('MODE') != 'feedback':
        outputs(feedback_ready='true')
        return
    explicit = os.environ.get('FEEDBACK_ISSUE', '')
    require(not explicit or re.fullmatch(r'[1-9]\d{0,9}', explicit), 'Invalid feedback issue')
    require(explicit or os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch', 'Manual feedback requires an issue number')
    require_current_main(os.environ['BASE_SHA'])
    if not explicit:
        if not automatic_feedback_budget():
            outputs(feedback_ready='false')
            print('Automatic feedback review daily limit reached; no AI call.')
            return
    issues = [{'number': int(explicit)}] if explicit else []
    if not explicit:
        for page_number in range(1, 9):
            batch = github(f'/issues?state=open&labels=book-feedback&per_page=25&page={page_number}&sort=updated&direction=asc')
            issues.extend(batch)
            if len(batch) < 25:
                break
    for item in issues[:200]:
        if 'pull_request' in item:
            continue
        try:
            issue, snapshot, digest = feedback_issue(item['number'])
        except ValueError:
            if explicit:
                raise
            continue
        if not explicit and 'feedback:pr-open' in [label.get('name') for label in issue.get('labels', [])]:
            continue
        if snapshot.get('deleted_at') or snapshot.get('status') != 'open':
            continue
        marker = feedback_marker(snapshot, digest)
        if feedback_reviewed(issue['number'], marker):
            continue
        page = snapshot.get('page', '')
        chapter = 'course/' + page if re.fullmatch(FEEDBACK_PAGE, page) and ('course/' + page) in book_pages() else ''
        is_test = snapshot.get('body', '').strip().casefold() in {'test', '테스트'}
        noop = snapshot.get('kind') == 'proposal' and snapshot.get('replacement') == snapshot.get('anchor', {}).get('exact')
        editable = bool(chapter and not is_test and not noop and not snapshot.get('deleted_at')
                        and snapshot.get('status') == 'open')
        outputs(feedback_ready='true', feedback_issue=issue['number'], feedback_sha=digest,
                feedback_chapter=chapter, feedback_editable=str(editable).lower())
        print('Selected reader feedback issue:', issue['number'])
        return
    outputs(feedback_ready='false')
    print('No unreviewed feedback snapshot; no AI call.')


def prepare(request):
    require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() == request['base_sha'],
            'Checkout does not match trusted workflow SHA')
    require_current_main(request['base_sha'])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'request.json').write_text(json.dumps(request, ensure_ascii=False, indent=2) + '\n')
    if request['mode'] == 'feedback':
        issue, snapshot, digest = feedback_issue(request['feedback_issue'])
        require(digest == request['feedback_sha'], 'Feedback changed after selection; start a new run')
        require(not feedback_reviewed(issue['number'], feedback_marker(snapshot, digest)), 'Feedback already reviewed')
        (OUT / 'feedback-snapshot.json').write_text(json.dumps({'issue_number': issue['number'],
            'fingerprint': digest, 'snapshot': snapshot}, ensure_ascii=False, indent=2) + '\n')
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
            base_sha=request['base_sha'], checked_date=request['checked_date'], chapter=request['chapter'])


def validate_result(result, request):
    schema_check(result, json.loads(SCHEMA.read_text()))
    require(result['mode'] == request['mode'] and result['base_sha'] == request['base_sha'], 'Proposal provenance mismatch')
    require(request['mode'] in EDIT_MODES or not result['edits'], 'Only editing modes can propose changes')
    if request['mode'] == 'feedback':
        require(request['feedback_editable'] or not result['edits'], 'This feedback is report-only')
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
    origin = (f"Reader feedback: #{request['feedback_issue']}; snapshot `{request['feedback_sha']}`\n\n"
              if request['mode'] == 'feedback' else '')
    return (f"# Continuous AI {request['mode']} proposal\n\n{origin}Base: `{request['base_sha']}`\n"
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
    if request['mode'] == 'feedback':
        _, _, digest = feedback_issue(request['feedback_issue'])
        require(digest == request['feedback_sha'], 'Feedback changed before PR creation; start a new run')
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
    if request['mode'] == 'feedback':
        _, _, digest = feedback_issue(request['feedback_issue'])
        require(digest == request['feedback_sha'], 'Feedback changed while preparing PR; start a new run')
    github('/git/refs', {'ref': 'refs/heads/' + branch, 'sha': new_commit['sha']})
    repo = os.environ['GITHUB_REPOSITORY']
    run_url = f'https://github.com/{repo}/actions/runs/{run}'
    body = (report(result, request) + f'\nCandidate build/tests and desktop/mobile screenshots: {run_url}\n\n'
            'The secret-free candidate job checked this base + proposal fingerprint before PR creation. '
            'This is not an ordinary exact-PR-head CI result. Bot-created PR workflows may need a maintainer to approve the workflow run. '
            'Before merge, approve the pending Check textbook run, or trigger it with a reviewed push or reopen, '
            'then check the current head SHA and rendering artifacts. Keep this PR draft until review is complete. '
            'No approval, merge, or publication was performed by this workflow.\n')
    if request['mode'] == 'feedback':
        body = f"<!-- book-feedback-fix:{request['feedback_issue']}:{request['feedback_sha']} -->\n" + body
    pr = github('/pulls', {'title': '[Continuous AI] ' + request['chapter'] + ' prose proposal',
                          'head': branch, 'base': 'main', 'draft': True, 'body': body})
    print('Created draft PR:', pr['html_url'])


def review_feedback(result, request):
    require(request['mode'] == 'feedback', 'Only feedback reviews can be posted')
    require_current_main(request['base_sha'])
    issue, snapshot, digest = feedback_issue(request['feedback_issue'])
    require(digest == request['feedback_sha'], 'Feedback changed before posting; start a new run')
    marker = feedback_marker(snapshot, digest)
    if feedback_reviewed(issue['number'], marker):
        print('This feedback snapshot already has an AI review.')
        return
    body = marker + '\n' + report(result, request)
    require(len(body.encode()) <= 50000, 'Feedback report exceeds limit')
    github(f"/issues/{issue['number']}/comments", {'body': body})
    print('Posted AI review to feedback issue:', issue['number'])


def main():
    command = sys.argv[1]
    if command == 'select-feedback':
        select_feedback()
        return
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
    elif command == 'review-feedback':
        review_feedback(result, request)
    else:
        raise ValueError('Unknown command')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, HTTPError) as error:
        # Do not print output payloads, request headers, tokens, or API response bodies.
        print(f'Continuous AI stopped: {error}', file=sys.stderr)
        sys.exit(1)
