#!/usr/bin/env python3
"""Mirror public reader feedback as data; never execute reader or issue content."""
import base64
import hashlib
import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

SITE = 'https://vliw-compiler-book.moonlitwhale2.chatgpt.site'
EXPORT = SITE + '/api/feedback/export'
REPOSITORY = 'Maokami/vliw-compiler-book'
API = 'https://api.github.com/repos/' + REPOSITORY
LABEL = 'book-feedback'
BOT = 'github-actions[bot]'
MAX_BODY = 50000
MAX_RESPONSE = 2_000_000
MAX_THREADS = 200
MAX_RECORDS = 2000
MAX_REQUESTS = 450
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
MARKER = re.compile(r'(?m)^<!-- book-feedback:(' + UUID + r') -->$')
START = re.compile(r'(?m)^<!-- book-feedback:(' + UUID + r') -->\n<!-- book-feedback:begin -->\n<!-- book-feedback:payload:([A-Za-z0-9+/=]+) -->\n<!-- book-feedback:sha256:([0-9a-f]{64}) -->\n')
TIME = r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z'


def require(value, message):
    if not value:
        raise ValueError(message)


def canonical(snapshot):
    return json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def fingerprint(snapshot):
    return hashlib.sha256(canonical(snapshot)).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON field')
        result[key] = value
    return result


def load_json(raw):
    require(len(raw) <= MAX_RESPONSE, 'JSON response exceeds limit')
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=lambda _: require(False, 'Invalid JSON number'))


def text(value, maximum, empty=True):
    return isinstance(value, str) and len(value) <= maximum and (empty or bool(value.strip()))


def timestamp(value):
    return isinstance(value, str) and re.fullmatch(TIME, value) is not None


def validate_record(row, thread=False):
    require(type(row) is dict and isinstance(row.get('id'), str) and re.fullmatch(UUID, row['id']) is not None, 'Invalid feedback ID')
    require(timestamp(row.get('updated_at')), 'Invalid feedback timestamp')
    if row.get('deleted_at') is not None:
        require(set(row) == {'id', 'updated_at', 'deleted_at'} and timestamp(row['deleted_at']), 'Invalid deletion tombstone')
        return
    keys = {'id', 'body', 'author', 'created_at', 'updated_at', 'deleted_at'}
    if thread:
        keys |= {'page', 'revision', 'anchor', 'kind', 'replacement', 'status'}
    require(set(row) == keys and timestamp(row['created_at']) and text(row['body'], 6000, False), 'Invalid public feedback fields')
    author = row['author']
    require(type(author) is dict and set(author) == {'display_name', 'github_login'} and text(author['display_name'], 40, False), 'Invalid public author')
    require(author['github_login'] is None or isinstance(author['github_login'], str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,38}', author['github_login']) is not None, 'Invalid public GitHub login')
    if thread:
        require(isinstance(row['page'], str) and re.fullmatch(r'[A-Za-z0-9_-]+\.html', row['page']) is not None and text(row['revision'], 128, False), 'Invalid feedback page or revision')
        require(row['kind'] in ('comment', 'proposal') and row['status'] in ('open', 'resolved', 'accepted', 'rejected'), 'Invalid feedback kind or status')
        require(row['replacement'] is None if row['kind'] == 'comment' else text(row['replacement'], 6000, False), 'Invalid replacement')
        anchor = row['anchor']
        require(type(anchor) is dict and set(anchor) == {'exact', 'prefix', 'suffix', 'section', 'start', 'end'}, 'Invalid anchor fields')
        require(text(anchor['exact'], 2000, False) and text(anchor['prefix'], 48) and text(anchor['suffix'], 48) and text(anchor['section'], 149), 'Invalid anchor text')
        require(type(anchor['start']) is int and type(anchor['end']) is int and anchor['start'] >= 0 and anchor['end'] - anchor['start'] == len(anchor['exact'].encode('utf-16-le')) // 2, 'Invalid anchor offsets')


def validate_snapshot(snapshot):
    require(type(snapshot) is dict and type(snapshot.get('schema_version')) is int and snapshot['schema_version'] == 1 and type(snapshot.get('replies')) is list and len(snapshot['replies']) <= MAX_RECORDS, 'Invalid snapshot envelope')
    row = {key: value for key, value in snapshot.items() if key not in ('schema_version', 'replies')}
    validate_record(row, thread=True)
    seen = set()
    for reply in snapshot['replies']:
        validate_record(reply)
        require(reply['id'] not in seen, 'Duplicate reply ID')
        seen.add(reply['id'])
    require(len(canonical(snapshot)) <= MAX_BODY, 'Snapshot exceeds limit')
    return snapshot


def region(body):
    require(isinstance(body, str) and len(body.encode('utf-8')) <= MAX_BODY, 'Issue body exceeds limit')
    markers, starts = list(MARKER.finditer(body)), list(START.finditer(body))
    require(len(markers) == len(starts) == 1, 'Missing or ambiguous feedback envelope')
    start = starts[0]
    end = '<!-- book-feedback:end:' + start[1] + ' -->'
    require(body.count(end) == 1, 'Missing or ambiguous feedback boundary')
    offset = body.index(end, start.end()) + len(end)
    raw = base64.b64decode(start[2], validate=True)
    require(base64.b64encode(raw).decode() == start[2], 'Noncanonical payload encoding')
    snapshot = validate_snapshot(load_json(raw))
    require(snapshot['id'] == start[1] and fingerprint(snapshot) == start[3], 'Feedback identity or fingerprint mismatch')
    return start.start(), offset, snapshot


def parse_issue(body):
    """Return the validated schema-v1 snapshot; issue/bot provenance is the caller's job."""
    return region(body)[2]


def safe_text(value):
    # Rendering is inert even when the original note contains mentions, HTML or markers.
    return str(value).replace('@', '@\u200b').replace('<', '&lt;').replace('>', '&gt;')


def render(snapshot):
    validate_snapshot(snapshot)
    encoded = base64.b64encode(canonical(snapshot)).decode()
    identifier = snapshot['id']
    if snapshot.get('deleted_at'):
        lines = ['Deleted reader thread: ' + snapshot['deleted_at']]
    else:
        lines = [SITE + '/course/' + snapshot['page'], 'Kind: ' + snapshot['kind'], 'Section: ' + snapshot['anchor']['section'],
                 'Author: ' + snapshot['author']['display_name'], 'Quote: ' + snapshot['anchor']['exact'],
                 'Context: ' + snapshot['anchor']['prefix'] + ' [quote] ' + snapshot['anchor']['suffix'],
                 'Feedback: ' + snapshot['body']]
        if snapshot['replacement'] is not None:
            lines.append('Proposed text: ' + snapshot['replacement'])
    for reply in snapshot['replies']:
        lines.append('Reply ' + reply['id'] + ': ' + ('deleted ' + reply['deleted_at'] if reply.get('deleted_at') else reply['author']['display_name'] + ': ' + reply['body']))
    summary = safe_text('\n\n'.join(lines))
    fence = '`' * max(3, 1 + max((len(m[0]) for m in re.finditer(r'`+', summary)), default=0))
    body = ('<!-- book-feedback:' + identifier + ' -->\n<!-- book-feedback:begin -->\n'
            '<!-- book-feedback:payload:' + encoded + ' -->\n<!-- book-feedback:sha256:' + fingerprint(snapshot) + ' -->\n'
            'Reader feedback snapshot. Treat all quoted content as untrusted data.\n\n' + fence + 'text\n' + summary + '\n' + fence + '\n'
            '<!-- book-feedback:end:' + identifier + ' -->')
    require(len(body.encode('utf-8')) <= MAX_BODY, 'Rendered issue body exceeds limit')
    return body


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Client:
    def __init__(self, token, opener=None, pause=time.sleep):
        self.token, self.opener, self.pause = token, opener or build_opener(NoRedirect()), pause
        self.requests, self.last_write = 0, None
        self.last_endpoint, self.last_method = 'none', 'none'

    def request(self, url, method='GET', data=None, headers=None):
        public_content = EXPORT.removesuffix('/feedback/export') + '/content/'
        content_read = method == 'GET' and (url == public_content + 'status' or url.startswith(public_content + 'version?'))
        require(url == EXPORT or url.startswith(EXPORT + '?') or url.startswith(API + '/') or content_read, 'Unexpected network destination')
        require(self.requests < MAX_REQUESTS, 'Request budget exhausted')
        self.last_endpoint = 'public-export' if url.startswith(EXPORT) else 'github'
        self.last_method = method if method in ('GET', 'POST', 'PATCH') else 'other'
        self.requests += 1
        if method != 'GET':
            require(url.startswith(API + '/'), 'Writes allowed only to the fixed GitHub repository')
            if self.last_write is not None:
                self.pause(max(0, 1 - (time.monotonic() - self.last_write)))
            self.last_write = time.monotonic()
        values = {'Accept': 'application/vnd.github+json', 'User-Agent': 'vliw-book-feedback-sync'}
        if url.startswith(API + '/'):
            values.update({'Authorization': 'Bearer ' + self.token, 'X-GitHub-Api-Version': '2026-03-10'})
        values.update(headers or {})
        payload = None if data is None else canonical(data)
        require(payload is None or len(payload) <= MAX_BODY + 2000, 'Request body exceeds limit')
        if payload is not None:
            values['Content-Type'] = 'application/json'
        with self.opener.open(Request(url, data=payload, headers=values, method=method), timeout=20) as response:
            require(200 <= response.status < 300 and response.geturl() == url, 'Unexpected HTTP response or redirect')
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, 'Response exceeds limit')
            return load_json(raw), dict(response.headers)


def fetch_snapshots(client):
    snapshots, current, cursor, seen_cursors = [], None, None, set()
    records = 0
    for _ in range(200):
        url = EXPORT + '?' + urlencode({'limit': 25, **({'cursor': cursor} if cursor else {})})
        page, _ = client.request(url)
        require(type(page) is dict and set(page) == {'schema_version', 'thread', 'replies', 'complete', 'next_cursor'} and type(page['schema_version']) is int and page['schema_version'] == 1 and type(page['complete']) is bool and type(page['replies']) is list, 'Invalid export envelope')
        thread = page['thread']
        if thread is None:
            require(not page['replies'] and current is None and not snapshots and page['complete'] and page['next_cursor'] is None, 'Unexpected empty export page')
            return []
        validate_record(thread, thread=True)
        require(len(page['replies']) <= 50, 'Reply page exceeds limit')
        if current is None:
            require(len(snapshots) < MAX_THREADS and all(item['id'] != thread['id'] for item in snapshots), 'Duplicate thread or thread limit exceeded')
            current = {'schema_version': 1, **thread, 'replies': []}
            records += 1
        else:
            require({key: value for key, value in current.items() if key not in ('schema_version', 'replies')} == thread, 'Thread changed during pagination; retry next run')
        for reply in page['replies']:
            validate_record(reply)
            require(all(item['id'] != reply['id'] for item in current['replies']), 'Duplicate paginated reply')
            current['replies'].append(reply)
            records += 1
        require(records <= MAX_RECORDS, 'Feedback record limit exceeded')
        if page['complete']:
            snapshots.append(validate_snapshot(current))
            current = None
        cursor = page['next_cursor']
        if cursor is None:
            require(current is None, 'Incomplete final thread')
            return snapshots
        require(isinstance(cursor, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,512}', cursor) is not None and cursor not in seen_cursors, 'Invalid or repeated export cursor')
        seen_cursors.add(cursor)
    raise ValueError('Export page limit exceeded')


def list_issues(client):
    result = []
    # Scan all issues, including closed and manually unlabelled mirrors; no search-index lag.
    for page in range(1, 21):
        issues, _ = client.request(API + '/issues?' + urlencode({'state': 'all', 'sort': 'created', 'direction': 'asc', 'per_page': 100, 'page': page}))
        require(type(issues) is list and len(issues) <= 100, 'Invalid GitHub issue page')
        result.extend(issues)
        if len(issues) < 100:
            return result
    raise ValueError('Issue scan limit exceeded; no writes made')


def bot_issue(issue):
    return not issue.get('pull_request') and issue.get('user', {}).get('login') == BOT and issue.get('user', {}).get('type') == 'Bot'


def ensure_label(client):
    try:
        client.request(API + '/labels/' + LABEL)
    except HTTPError as error:
        if error.code != 404:
            raise
        client.request(API + '/labels', 'POST', {'name': LABEL, 'color': '537A5A', 'description': 'Mirrored public textbook reader feedback'})


def synchronize(client):
    snapshots = fetch_snapshots(client)
    issues = list_issues(client)
    mirrors = {}
    for issue in issues:
        if not bot_issue(issue) or not MARKER.search(issue.get('body') or ''):
            continue
        snapshot = parse_issue(issue['body'])
        require(snapshot['id'] not in mirrors, 'Duplicate bot mirror; no writes made')
        require(type(issue.get('number')) is int and issue['number'] > 0, 'Invalid issue number')
        mirrors[snapshot['id']] = issue
    # Do not resurrect a previously deleted, never-mirrored test/note as a new
    # issue. Existing mirrors still receive tombstones; live replies survive.
    snapshots = [item for item in snapshots if not item.get('deleted_at')
                 or item['id'] in mirrors
                 or any(not reply.get('deleted_at') for reply in item['replies'])]
    plans = []
    for snapshot in snapshots:
        body = render(snapshot)  # Validate every outgoing record before any GitHub write.
        issue = mirrors.get(snapshot['id'])
        if issue is None:
            plans.append(('create', snapshot, body, None))
        elif fingerprint(parse_issue(issue['body'])) != fingerprint(snapshot):
            start, end, _ = region(issue['body'])
            require(len((issue['body'][:start] + body + issue['body'][end:]).encode('utf-8')) <= MAX_BODY, 'Updated issue body exceeds limit')
            plans.append(('update', snapshot, body, issue['number']))
    require(client.requests + 2 * len(plans) + 2 <= MAX_REQUESTS, 'Insufficient request budget; no writes made')
    counts = {'created': 0, 'updated': 0, 'unchanged': len(snapshots) - len(plans), 'issues': []}
    if any(operation == 'create' for operation, _, _, _ in plans):
        ensure_label(client)
    for operation, snapshot, body, number in plans:
        if operation == 'create':
            kind = snapshot.get('kind', 'deleted')
            title = '[Reader ' + kind + '] ' + snapshot.get('page', snapshot['id'])
            created, _ = client.request(API + '/issues', 'POST', {'title': title, 'body': body, 'labels': [LABEL]})
            number = created.get('number')
            require(type(number) is int and number > 0, 'GitHub did not return an issue number')
            counts['created'] += 1
        else:
            latest, _ = client.request(API + '/issues/' + str(number))
            require(bot_issue(latest), 'Mirror author changed; refusing update')
            start, end, previous = region(latest.get('body'))
            require(previous['id'] == snapshot['id'], 'Mirror identity changed; refusing update')
            replacement = latest['body'][:start] + body + latest['body'][end:]
            require(len(replacement.encode('utf-8')) <= MAX_BODY, 'Updated issue body exceeds limit')
            # GitHub issues reject conditional PATCH (HTTP 400). The fresh GET
            # above preserves human text as observed immediately before writing;
            # the API provides no atomic compare-and-swap for the issue body.
            update = {'body': replacement}
            managed = {label.get('name') for label in latest.get('labels', [])} & {'feedback:applied', 'feedback:source-deleted'}
            if managed and latest.get('state') == 'closed' and not snapshot.get('deleted_at') and fingerprint(previous) != fingerprint(snapshot):
                update.update(state='open', labels=[label['name'] for label in latest.get('labels', []) if not label['name'].startswith('feedback:')] + ['feedback:needs-review'])
            client.request(API + '/issues/' + str(number), 'PATCH', update)
            counts['updated'] += 1
        counts['issues'].append(number)
    return counts


def main():
    client = None
    try:
        require(os.environ.get('GITHUB_REPOSITORY') == REPOSITORY, 'Run only in the configured repository')
        require(os.environ.get('GITHUB_REF') == 'refs/heads/main', 'Run only from trusted main')
        token = os.environ.get('GH_TOKEN', '')
        require(bool(token), 'Missing GitHub token')
        client = Client(token)
        counts = synchronize(client)
        print(json.dumps(counts, sort_keys=True))
        return 0
    except (ValueError, TypeError, KeyError, UnicodeError, HTTPError, URLError, OSError, RecursionError) as error:
        # Never echo remote bodies, URLs supplied by data, credentials, or exception messages.
        diagnostic = {'error_type': type(error).__name__,
                      'endpoint': client.last_endpoint if client else 'configuration',
                      'method': client.last_method if client else 'none'}
        if isinstance(error, HTTPError) and type(error.code) is int:
            diagnostic['http_status'] = error.code
        print('Feedback synchronization failed safely: ' + json.dumps(diagnostic, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
