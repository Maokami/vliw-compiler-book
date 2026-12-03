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
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/continuous-ai'
SCHEMA = ROOT / '.github/continuous-ai/schema.json'
MAX_BYTES = 32000
EDIT_MODES = {'edit', 'feedback'}
DEFAULT_MAX_TURNS = 12
RESEARCH_MAX_TURNS = 16
LOCAL_TOOLS = 'Read,Glob,Grep'
WEB_TOOLS = 'WebSearch,WebFetch'
DENIED_TOOLS = 'mcp__*,Bash,Write,Edit,NotebookEdit,Agent,Task'
# Budget 5 opening reads + 2 searches + 3 fetches + 1 other lookup = 11 calls.
# At one call per turn, 16 - 11 leaves 5 turns for structured output, the final
# response, and possible schema retries. A turn can include multiple calls.
RESEARCH_BUDGET = {'tool_calls': 11, 'web_searches': 2, 'web_fetches': 3}
FEEDBACK_TASK = '검증된 독자 의견 한 건을 자료로 검토하고, 필요한 경우에만 해당 본문의 작은 수정안을 제안한다.'
# Editable pages: a numbered chapter (edit) or also the first page (feedback), and only
# if the current edition lists it in this trusted checkout's course/assets/course.js.
CHAPTER_PAGE = r'ch\d{2}-[a-z]+\.html'
FEEDBACK_PAGE = r'(?:index|ch\d{2}-[a-z]+)\.html'
# Candidate-check steps in workflow order, as (step id, reported check name). The status that
# leaves that job holds only these names, fixed result codes and trusted test ids, never output.
CANDIDATE_CHECKS = (('apply', 'revalidate'), ('setup_node', 'setup-node'), ('setup_python', 'setup-python'),
                    ('npm_ci', 'npm ci'), ('build', 'npm run build'), ('npm_test', 'npm test'),
                    ('check_pages', 'check_pages'), ('test_core', 'test_core'), ('test_accel', 'test_accel'),
                    ('browsers', 'browser setup'), ('test_ui', 'npm run test:ui'), ('render', 'continuous_render'))
STEP_RESULTS = {'success': 'passed', 'failure': 'failed', 'cancelled': 'cancelled'}  # anything else: not-run
CHECK_RESULTS = {'passed', 'failed', 'cancelled', 'not-run'}
STATUS_FILE = 'candidate-status.json'
STATUS_KEYS = {'schema_version', 'base_sha', 'proposal_sha', 'has_edits', 'checks',
               'python_tests', 'node_tests', 'other_failures'}
STATUS_BYTES = 4096
# Deeply nested JSON raises RecursionError; any malformed status must become `status-invalid`.
STATUS_ERRORS = (ValueError, TypeError, RecursionError)
NOTICE_CHARS = 4000
MAX_NAMED_TESTS = 8
PYTHON_TEST = re.compile(r'(test_[a-z0-9_]{1,60})\.([A-Za-z][A-Za-z0-9_]{0,60})\.(test_[A-Za-z0-9_]{1,100})')
NODE_TEST = re.compile(r'tests/[a-z0-9][a-z0-9-]{0,60}\.test\.mjs')
# Fixed guidance for a failing test module, shown only if its path exists in the trusted checkout.
TEST_HINTS = {'test_refgraph': ('docs/renumber-exclusions.json',
                                'if the proposal changed a sentence listed as a renumbering exclusion fragment, '
                                'that fragment has to change with it; a human makes that edit')}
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
    token = os.environ['GH_TOKEN']
    if path == '/pulls' and data is not None:
        token = os.environ.get('GH_PR_TOKEN', token)
    req = Request('https://api.github.com/repos/' + repo + path,
                  data=None if data is None else json.dumps(data).encode(),
                  headers={'Authorization': 'Bearer ' + token,
                           'Accept': 'application/vnd.github+json',
                           'X-GitHub-Api-Version': '2022-11-28',
                           'Content-Type': 'application/json'})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def require_current_main(base):
    require(github('/git/ref/heads/main')['object']['sha'] == base,
            'main advanced since this run began; start a new run')


def main_state(base):
    """'current' if main still equals base, 'advanced' if main has moved on from it; stop otherwise.

    Only the feedback report accepts a moved main: its comment names the base it reviewed, and the
    candidate check before it takes minutes. Selection, prepare and draft keep require_current_main.
    """
    head = github('/git/ref/heads/main')['object']['sha']
    if head == base:
        return 'current'
    require(isinstance(head, str) and re.fullmatch('[0-9a-f]{40}', head), 'Invalid main SHA')
    # GitHub compares base...head; 'ahead' with nothing behind means base is an ancestor of main.
    compare = github(f'/compare/{base}...{head}?per_page=1')
    require(type(compare) is dict and compare.get('status') == 'ahead' and compare.get('behind_by') == 0
            and (compare.get('merge_base_commit') or {}).get('sha') == base,
            "main no longer contains this run's base; start a new run")
    return 'advanced'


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
    tools = LOCAL_TOOLS
    disallowed_tools = DENIED_TOOLS
    if request['mode'] in ('research', 'edit'):
        tools += ',' + WEB_TOOLS
    else:
        disallowed_tools += ',' + WEB_TOOLS
    max_turns = DEFAULT_MAX_TURNS
    if request['mode'] == 'research':
        request = dict(request, research_budget=RESEARCH_BUDGET)
        max_turns = RESEARCH_MAX_TURNS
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
            base_sha=request['base_sha'], checked_date=request['checked_date'], chapter=request['chapter'],
            max_turns=max_turns, tools=tools, disallowed_tools=disallowed_tools)


def validate_result(result, request, *, schema=None):
    if schema is None:
        schema = json.loads(SCHEMA.read_text())
    schema_check(result, schema)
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
        require(date == '' or re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?', date),
                'Invalid publication date')
        if date:
            # Validate calendar fields without inventing missing precision in the report.
            parts = [int(part) for part in date.split('-')]
            dt.date(parts[0], parts[1] if len(parts) >= 2 else 1,
                    parts[2] if len(parts) == 3 else 1)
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


def report(result, request, *, fence_citations=False):
    entries = []
    for source in result['sources']:
        citation = (f"{source['evidence']}; publication={source['publication_date'] or 'unknown'}; "
                    f"checked={source['checked_date']}: {source['url']}")
        claim = source['title'] + ': ' + source['claim']
        entries.append(fenced(citation + '\n' + claim) if fence_citations or request['mode'] == 'feedback'
                       else '- ' + citation + '\n' + fenced(claim))
    sources = '\n'.join(entries)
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


def trusted_python_test(name):
    """A unittest id whose module, class and method this trusted checkout defines; safe to show."""
    match = PYTHON_TEST.fullmatch(name) if isinstance(name, str) else None
    path = match and ROOT / 'tests' / (match[1] + '.py')
    if not path or not path.is_file() or path.is_symlink():
        return False
    source = path.read_text()
    return bool(re.search(rf'^class {match[2]}\b', source, re.M) and re.search(rf'^    def {match[3]}\(', source, re.M))


def trusted_node_test(name):
    """A Node test file this trusted checkout defines; safe to show."""
    path = ROOT / name if isinstance(name, str) and NODE_TEST.fullmatch(name) else None
    return bool(path and path.is_file() and not path.is_symlink())


def checked_test_names(value):
    require(type(value) is dict and set(value) == {'python_tests', 'node_tests', 'other_failures'},
            'Invalid failing-test fields')
    for key, trusted in (('python_tests', trusted_python_test), ('node_tests', trusted_node_test)):
        names = value[key]
        require(type(names) is list and len(names) <= MAX_NAMED_TESTS and all(trusted(name) for name in names)
                and len(set(names)) == len(names), 'Untrusted failing-test name')
    require(type(value['other_failures']) is int and 0 <= value['other_failures'] <= 9999, 'Invalid failure count')
    return value


def failed_tests():
    """Name what fails when this trusted code re-runs the two halves of `npm test`.

    Only unittest ids and Node file exit codes are kept. Tracebacks, assertion messages, subTest
    parameters and test output can quote candidate prose, so they stay in the job log.
    """
    tests = ROOT / 'tests'
    result = unittest.TestResult()
    unittest.TestLoader().discover(str(tests), pattern='test_*.py', top_level_dir=str(tests)).run(result)
    failed = [test for test, _ in result.failures + result.errors] + list(result.unexpectedSuccesses)
    # A subTest's own id carries its parameters; name the enclosing test method instead.
    names = list(dict.fromkeys(getattr(test, 'test_case', test).id() for test in failed))
    python = [name for name in names if trusted_python_test(name)]
    node = []
    for path in sorted(tests.glob('*.test.mjs')):
        try:
            code = subprocess.run(['node', '--test', 'tests/' + path.name], cwd=ROOT, timeout=300).returncode
        except subprocess.TimeoutExpired:
            code = 1
        if code:
            node.append('tests/' + path.name)
    trusted = [name for name in node if trusted_node_test(name)]
    other = (len(names) - len(python) + len(node) - len(trusted)
             + max(0, len(python) - MAX_NAMED_TESTS) + max(0, len(trusted) - MAX_NAMED_TESTS))
    return {'python_tests': python[:MAX_NAMED_TESTS], 'node_tests': trusted[:MAX_NAMED_TESTS],
            'other_failures': min(other, 9999)}


def candidate_status(env):
    """Fixed-format status of one candidate-check job, built from GitHub's own step outcomes."""
    base = env.get('BASE_SHA', '')
    require(re.fullmatch('[0-9a-f]{40}', base), 'Invalid base SHA')
    checks = {name: STEP_RESULTS.get(env.get('OUTCOME_' + step.upper(), ''), 'not-run') for step, name in CANDIDATE_CHECKS}
    named = {'python_tests': [], 'node_tests': [], 'other_failures': 0}
    listed = ROOT / 'build/continuous-ai/failed-tests.json'
    if checks['npm test'] == 'failed' and listed.is_file() and not listed.is_symlink():
        try:
            named = checked_test_names(load_json(listed.read_text()))
        except STATUS_ERRORS:
            named['other_failures'] = 1
    status = {'schema_version': 1, 'base_sha': base,
              'proposal_sha': env.get('PROPOSAL_SHA', '') if checks['revalidate'] == 'passed' else '',
              'has_edits': env.get('HAS_EDITS') == 'true' and checks['revalidate'] == 'passed', 'checks': checks, **named}
    raw = json.dumps(status, separators=(',', ':'))
    checked_status(raw, base, status['proposal_sha'])  # the report jobs apply this same check
    return raw


def checked_status(raw, base, proposal_sha):
    """Validate a candidate-check status before a report shows it; it crossed a job boundary."""
    require(len(raw.encode('utf-8')) <= STATUS_BYTES, 'Candidate status exceeds limit')
    status = load_json(raw)
    require(type(status) is dict and set(status) == STATUS_KEYS, 'Invalid candidate status fields')
    checks = status['checks']
    require(type(checks) is dict and set(checks) == {name for _, name in CANDIDATE_CHECKS}
            and all(isinstance(value, str) and value in CHECK_RESULTS for value in checks.values()),
            'Invalid candidate check results')
    passed = checks['revalidate'] == 'passed'
    require(type(status['schema_version']) is int and status['schema_version'] == 1
            and status['base_sha'] == base and status['proposal_sha'] == (proposal_sha if passed else '')
            and (not passed or re.fullmatch('[0-9a-f]{64}', status['proposal_sha']))
            and type(status['has_edits']) is bool and (passed or not status['has_edits']),
            'Candidate status is for another base or proposal')
    checked_test_names({key: status[key] for key in ('python_tests', 'node_tests', 'other_failures')})
    return status


def received_status():
    """The status a report job downloaded, or None when the artifact is absent."""
    path = ROOT / 'build/candidate-status' / STATUS_FILE
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        return ''
    with path.open('rb') as handle:
        data = handle.read(STATUS_BYTES + 1)
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return ''


# A cancelled run posts nothing (the report jobs use !cancelled()). A cancelled check job that
# still reaches a report is assumed to be one GitHub stopped at its timeout-minutes limit; this
# is not documented behaviour (see docs/continuous-ai.md) and only affects what is shown.
NOTICE_REASONS = {'check-failed': 'a check failed',
                  'check-cancelled': 'the check job was stopped before it finished, usually by its time limit',
                  'status-missing': 'the check job left no status; see the run log',
                  'status-invalid': 'its status failed validation and is not shown; see the run log'}


def candidate_notice(job_result, raw, base, proposal_sha):
    """Fixed Markdown for a candidate check that did not pass; '' when it passed or never ran.

    GitHub's job result decides failure. The artifact adds only enumerated check names, result
    codes, test ids this trusted checkout defines and fixed hints; no proposal or test text.
    """
    if job_result not in ('failure', 'cancelled'):
        return ''
    status, code = None, 'status-missing'
    if raw is not None:
        try:
            status = checked_status(raw, base, proposal_sha)
            code = 'check-cancelled' if job_result == 'cancelled' else 'check-failed'
        except STATUS_ERRORS:
            code = 'status-invalid'
    lines = ['## Candidate check did not pass', '',
             f'Reason: `{code}` ({NOTICE_REASONS[code]}). No draft PR was created from this proposal.',
             'This section holds only fixed check names, result codes and test ids from trusted workflow code; '
             'proposal text and test output stay in the run log and artifacts.']
    if status:
        lines.append('')
        lines += [f'- `{name}`: `{status["checks"][name]}`' for _, name in CANDIDATE_CHECKS
                  if status['checks'][name] != 'passed']
        named = status['python_tests'] + status['node_tests']
        if named:
            lines += ['', 'Failing on a trusted re-run of `npm test`: ' + ', '.join(f'`{name}`' for name in named) + '.']
        if status['other_failures']:
            lines.append(f"Other failing tests without a trusted name: {status['other_failures']}.")
        for module, (path, hint) in TEST_HINTS.items():
            if any(name.startswith(module + '.') for name in status['python_tests']) and (ROOT / path).is_file():
                lines.append(f'Hint: {hint} (`{path}`).')
    lines += ['', 'To reproduce, apply `proposal.patch` from the `continuous-proposal` artifact to the base commit '
              'and run the named check. A human decides any follow-up edit.']
    run, repo = os.environ.get('GITHUB_RUN_ID', ''), os.environ.get('GITHUB_REPOSITORY', '')
    if re.fullmatch(r'\d{1,20}', run) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}', repo):
        lines.append(f'Run: https://github.com/{repo}/actions/runs/{run}')
    notice = '\n'.join(lines) + '\n'
    require(len(notice) <= NOTICE_CHARS, 'Candidate notice exceeds limit')
    return notice


# Fixed text for a review of an edit proposal posted after main moved past the run's base.
MAIN_ADVANCED_NOTICE = ('## main moved during this run\n\n'
                        'Reason: `main-advanced`. This review and its candidate check used the base commit above, '
                        'which current main still contains. The draft job creates a PR only while main equals that '
                        'base, so expect no draft PR from this run. A human decides whether to carry '
                        '`proposal.patch` from the `continuous-proposal` artifact (kept 14 days) to current main.\n')


def candidate_summary(job_result, raw, base, proposal_sha):
    """Run-summary text for every candidate check: the failure notice, or one fixed line."""
    notice = candidate_notice(job_result, raw, base, proposal_sha)
    if notice:
        return notice
    try:
        edits = raw is None or checked_status(raw, base, proposal_sha)['has_edits']
    except STATUS_ERRORS:
        edits = True
    if job_result == 'success' and not edits:
        return '## Candidate check\n\nNo prose edits were proposed, so nothing was built or checked.\n'
    if job_result == 'success':
        return ('## Candidate check passed\n\nThe separate draft job checks main again before it creates '
                'at most one draft PR.\n')
    return '## Candidate check\n\nThe candidate check did not run.\n'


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
            'The GitHub App triggers Check textbook automatically. When the workflow uses GITHUB_TOKEN, '
            'a maintainer may need to select Approve workflows to run or trigger CI with a reviewed push or reopen. '
            'Check the current PR head SHA and rendering artifacts before merging. Keep this PR draft until review is complete. '
            'No approval, merge, or publication was performed by this workflow.\n')
    if request['mode'] == 'feedback':
        body = f"<!-- book-feedback-fix:{request['feedback_issue']}:{request['feedback_sha']} -->\n" + body
    pr = github('/pulls', {'title': '[Continuous AI] ' + request['chapter'] + ' prose proposal',
                          'head': branch, 'base': 'main', 'draft': True, 'body': body})
    print('Created draft PR:', pr['html_url'])


def review_feedback(result, request, notice='', edits=False):
    # One comment per feedback snapshot: the marker also keeps a candidate-check notice from repeating.
    require(request['mode'] == 'feedback', 'Only feedback reviews can be posted')
    # The report waits for the candidate check, so main may move first; the comment names its base,
    # so that base only has to stay on main. The draft job still needs main to equal it.
    moved = main_state(request['base_sha']) == 'advanced'
    issue, snapshot, digest = feedback_issue(request['feedback_issue'])
    require(digest == request['feedback_sha'], 'Feedback changed before posting; start a new run')
    marker = feedback_marker(snapshot, digest)
    if feedback_reviewed(issue['number'], marker):
        print('This feedback snapshot already has an AI review.')
        return
    # Report-only feedback never has a draft, and its Base line already names the commit it read.
    sections = [notice] if notice else []
    if moved and edits:
        sections.append(MAIN_ADVANCED_NOTICE)
    body = marker + '\n' + report(result, request) + ''.join('\n' + section for section in sections)
    require(len(body.encode()) <= 50000, 'Feedback report exceeds limit')
    github(f"/issues/{issue['number']}/comments", {'body': body})
    print('Posted AI review to feedback issue:', issue['number'])


def main():
    command = sys.argv[1]
    if command == 'select-feedback':
        select_feedback()
        return
    # The candidate job's two status commands read no proposal, so they still run after its revalidation fails.
    if command in ('failed-tests', 'candidate-status'):
        out = ROOT / 'build/continuous-ai'
        out.mkdir(parents=True, exist_ok=True)
        if command == 'failed-tests':
            (out / 'failed-tests.json').write_text(json.dumps(failed_tests()))
        else:
            (out / STATUS_FILE).write_text(candidate_status(os.environ))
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
    elif command in ('review-feedback', 'candidate-summary'):
        checked = (os.environ.get('CANDIDATE_RESULT', ''), received_status(), request['base_sha'], fingerprint(result))
        if command == 'review-feedback':
            review_feedback(result, request, candidate_notice(*checked), edits=proposed is not None)
        else:
            summary = candidate_summary(*checked)
            print(summary)
            if os.environ.get('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
                    output.write(summary)
    else:
        raise ValueError('Unknown command')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, HTTPError) as error:
        # Do not print output payloads, request headers, tokens, or API response bodies.
        print(f'Continuous AI stopped: {error}', file=sys.stderr)
        sys.exit(1)
