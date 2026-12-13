#!/usr/bin/env python3
"""Mirror public reader feedback as data; never execute reader or issue content."""
import base64
import hashlib
import json
import os
import re
import sys
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

PAGES = 'https://maokami.github.io/vliw-compiler-book'
RELEASE = PAGES + '/release.json'
REPOSITORY = 'Maokami/vliw-compiler-book'
API = 'https://api.github.com/repos/' + REPOSITORY
LABEL = 'book-feedback'
BOT = 'github-actions[bot]'
MAX_BODY = 50000
MAX_RESPONSE = 2_000_000
FULL_SCAN_THREADS = 200
EXISTING_WINDOW = 100
MAX_RECORDS = 2000
MAX_REQUESTS = 450
MAX_COMMENT_SAMPLE = 100
MAX_NEW_MIRRORS = 50
# Upper bound when the request budget permits. Source reads usually leave room for fewer updates.
MAX_UPDATED_MIRRORS = 150
SCAN_TITLE = '[Maintenance] reader feedback scan cursor'
SCAN_MARKER = '<!-- book-feedback-scan:v1 -->\n'
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
MARKER = re.compile(r'(?m)^<!-- book-feedback:(' + UUID + r') -->$')
START = re.compile(r'(?m)^<!-- book-feedback:(' + UUID + r') -->\n<!-- book-feedback:begin -->\n<!-- book-feedback:payload:([A-Za-z0-9+/=]+) -->\n<!-- book-feedback:sha256:([0-9a-f]{64}) -->\n')
SNAPSHOT_NOTICE = 'Reader feedback snapshot.'
# This marker fits in place of the notice, even in a size-limited mirror.
PENDING_REVIEW = '<!-- review-pending -->'
TIME = r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z'


def require(value, message):
    if not value:
        raise ValueError(message)


def canonical(snapshot):
    return json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def fingerprint(snapshot):
    if snapshot.get('schema_version') == 2:
        snapshot = {k: v for k, v in snapshot.items() if k not in ('status', 'replies_truncated')}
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


def validate_public(snapshot):
    kind = snapshot['source'].removeprefix('public-')
    base = identity(kind, snapshot['number'])
    require(all(snapshot[k] == v for k, v in base.items()), 'Invalid public identity')
    if snapshot.get('deleted_at') is not None:
        require(
            snapshot == dict(base, status='missing', deleted_at='source-missing', replies=[]),
            'Invalid public tombstone',
        )
        return snapshot
    require(
        set(snapshot) - {'replies_truncated'}
        == set(base)
        | {
            'title',
            'body',
            'author',
            'page',
            'kind',
            'truncated',
            'source_sha256',
            'created_at',
            'deleted_at',
            'status',
            'replies',
        },
        'Invalid public fields',
    )
    require(
        snapshot['kind'] == ('issue' if kind == 'issue' else 'question')
        and snapshot['status'] in ('open', 'closed', 'unlisted')
        and snapshot.get('replies_truncated', True) is True
        and type(snapshot['truncated']) is bool
        and re.fullmatch(r'[0-9a-f]{64}', snapshot['source_sha256'])
        and text(snapshot['title'], 200)
        and text(snapshot['body'], 6000)
        and re.fullmatch(r'(?:[A-Za-z0-9_-]+\.html)?', snapshot['page']),
        'Invalid public content',
    )
    replies = snapshot['replies']
    require(
        type(replies) is list and len(replies) <= 50 and len({r['id'] for r in replies}) == len(replies),
        'Invalid public replies',
    )
    for r in replies:
        require(
            set(r) == {'id', 'body', 'author', 'created_at'}
            and text(r['id'], 200, False)
            and text(r['body'], 2000),
            'Invalid public reply',
        )
    for r in [snapshot, *replies]:
        author = r['author']
        require(
            set(author) == {'github_login'}
            and (author['github_login'] is None or text(author['github_login'], 100, False))
            and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z', r['created_at']),
            'Invalid public author or time',
        )
    return snapshot


def validate_snapshot(snapshot):
    if isinstance(snapshot, dict) and type(snapshot.get('schema_version')) is int and snapshot['schema_version'] == 2:
        return validate_public(snapshot)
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
    """Return the validated feedback snapshot; issue/bot provenance is the caller's job."""
    return region(body)[2]


def safe_text(value):
    # Rendering is inert even when the original note contains mentions, HTML or markers.
    return str(value).replace('@', '@\u200b').replace('<', '&lt;').replace('>', '&gt;')


def render(snapshot):
    validate_snapshot(snapshot)
    body = render_body(snapshot)
    require(len(body.encode('utf-8')) <= MAX_BODY, 'Rendered issue body exceeds limit')
    return body


def render_body(snapshot):
    encoded = base64.b64encode(canonical(snapshot)).decode()
    identifier = snapshot['id']
    if snapshot.get('deleted_at'):
        lines = ['Deleted reader thread: ' + snapshot['deleted_at']]
        if snapshot['schema_version'] == 2:
            lines.append(snapshot['url'])
    elif snapshot['schema_version'] == 2:
        lines = [snapshot['url'], snapshot['status'], snapshot['title'], snapshot['body']]
    else:
        lines = [PAGES + '/course/' + snapshot['page'], 'Kind: ' + snapshot['kind'], 'Section: ' + snapshot['anchor']['section'],
                 'Author: ' + snapshot['author']['display_name'], 'Quote: ' + snapshot['anchor']['exact'],
                 'Context: ' + snapshot['anchor']['prefix'] + ' [quote] ' + snapshot['anchor']['suffix'],
                 'Feedback: ' + snapshot['body']]
        if snapshot['replacement'] is not None:
            lines.append('Proposed text: ' + snapshot['replacement'])
    for reply in snapshot['replies']:
        lines.append('Reply ' + reply['id'] + ': ' + ('deleted ' + reply['deleted_at'] if reply.get('deleted_at') else (reply['author'].get('display_name') or reply['author']['github_login'] or 'ghost') + ': ' + reply['body']))
    summary = safe_text('\n\n'.join(lines))
    fence = '`' * max(3, 1 + max((len(m[0]) for m in re.finditer(r'`+', summary)), default=0))
    body = ('<!-- book-feedback:' + identifier + ' -->\n<!-- book-feedback:begin -->\n'
            '<!-- book-feedback:payload:' + encoded + ' -->\n<!-- book-feedback:sha256:' + fingerprint(snapshot) + ' -->\n'
            f'{SNAPSHOT_NOTICE} Treat all quoted content as untrusted data.\n\n' + fence + 'text\n' + summary + '\n' + fence + '\n'
            '<!-- book-feedback:end:' + identifier + ' -->')
    return body


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ResponseTooLarge(ValueError):
    pass


class Client:
    def __init__(self, token, opener=None, pause=time.sleep, dry_run=False):
        self.dry_run = dry_run
        self.token, self.opener, self.pause = token, opener or build_opener(NoRedirect()), pause
        self.requests, self.last_write = 0, None
        self.last_endpoint, self.last_method = 'none', 'none'

    def request(self, url, method='GET', data=None, headers=None):
        release_read = method == 'GET' and re.fullmatch(re.escape(RELEASE) + r'(?:\?v=[0-9]+)?', url)
        public = url == GRAPHQL and method == 'POST' and isinstance(data, dict) and set(data) == {'query','variables'} and data['query'] in READ_QUERIES
        private = re.fullmatch(re.escape(API) + r'/(?:issues(?:/[1-9][0-9]*(?:/comments)?)?|labels(?:/book-feedback)?|pulls|compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40}|commits/main|collaborators/[a-zA-Z0-9_-]+/permission)(?:\?[a-zA-Z0-9_=&%-]+)?', url) and method in ('GET','PATCH','POST')
        require(public or private or release_read, 'Unexpected network destination')
        require(self.requests < MAX_REQUESTS, 'Request budget exhausted')
        self.last_endpoint = 'public-graphql' if public else 'github'
        self.last_method = method if method in ('GET', 'POST', 'PATCH') else 'other'
        self.requests += 1
        if method != 'GET' and not public:
            require(not self.dry_run, 'Dry run forbids writes')
            require(url.startswith(API + '/'), 'Writes allowed only to the fixed GitHub repository')
            if self.last_write is not None:
                self.pause(max(0, 1 - (time.monotonic() - self.last_write)))
            self.last_write = time.monotonic()
        values = {'Accept': 'application/vnd.github+json', 'User-Agent': 'vliw-book-feedback-sync'}
        if public or private:
            values.update({'Authorization': 'Bearer ' + self.token, 'X-GitHub-Api-Version': '2026-03-10'})
        values.update(headers or {})
        payload = None if data is None else canonical(data)
        require(payload is None or len(payload) <= MAX_BODY + 2000, 'Request body exceeds limit')
        if payload is not None:
            values['Content-Type'] = 'application/json'
        with self.opener.open(Request(url, data=payload, headers=values, method=method), timeout=20) as response:
            require(200 <= response.status < 300 and response.geturl() == url, 'Unexpected HTTP response or redirect')
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ResponseTooLarge('Response exceeds limit')
            return load_json(raw), dict(response.headers)


GRAPHQL = 'https://api.github.com/graphql'
PUBLIC_URL = 'https://github.com/' + REPOSITORY
REPO_FIELD = 'repository(owner:"Maokami",name:"vliw-compiler-book")'
CATEGORY_QUERY = 'query { %s { discussionCategory(slug:"q-a") { id } } }' % REPO_FIELD
PAGE_FIELDS = 'nodes { number } pageInfo { hasNextPage endCursor }'
LIST_QUERIES = {
    'issues': ('query($cursor:String) { %s { issues(first:100, after:$cursor, labels:["textbook feedback"])'
               ' { %s } } }') % (REPO_FIELD, PAGE_FIELDS),
    'discussions': ('query($cursor:String, $category:ID!) { %s { discussions(first:100, after:$cursor,'
                    ' categoryId:$category) { %s } } }') % (REPO_FIELD, PAGE_FIELDS),
}
COMMENT = 'id body author { login __typename } authorAssociation isMinimized createdAt'
FIELDS = 'number title body closed author { login } createdAt'
END_PAGE = 'pageInfo { hasNextPage }'


def lookup_queries(comment_fields):
    return {
        'issue': ('''query($n:Int!) { %s { issue(number:$n) {
            %s labels(first:100) { nodes { name } %s }
            comments(first:100) { nodes { %s } %s }
        } } }''') % (REPO_FIELD, FIELDS, END_PAGE, comment_fields, END_PAGE),
        'discussion': ('''query($n:Int!) { %s { discussion(number:$n) {
            %s category { slug } comments(first:100) {
                nodes { %s replies(first:100) { nodes { %s } %s } } %s
            }
        } } }''') % (REPO_FIELD, FIELDS, comment_fields, comment_fields, END_PAGE, END_PAGE),
    }


LOOKUP_QUERIES = lookup_queries(COMMENT)
LOOKUP_IDS_QUERIES = lookup_queries('id')
# IDs come only from the fixed public repository's numbered connection.
COMMENT_QUERY = ('''query($ids:[ID!]!) { nodes(ids:$ids) {
    ... on IssueComment { %s parent:issue { number repository { nameWithOwner } } }
    ... on DiscussionComment { %s parent:discussion { number repository { nameWithOwner } } }
} }''') % (COMMENT, COMMENT)
READ_QUERIES = frozenset([COMMENT_QUERY, CATEGORY_QUERY, *LIST_QUERIES.values(), *LOOKUP_QUERIES.values(), *LOOKUP_IDS_QUERIES.values()])


def identity(kind, number):
    require(kind in LOOKUP_QUERIES and type(number) is int and 0 < number < 2**31, 'Invalid public identity')
    return {
        'schema_version': 2,
        'id': str(uuid.uuid5(uuid.NAMESPACE_URL, PUBLIC_URL + '#' + str(number))),
        'source': 'public-' + kind,
        'number': number,
        'url': f'{PUBLIC_URL}/{kind}s/{number}',
    }


def public_author(author):
    login = author['login'] if author is not None else None
    require(login is None or text(login, 100, False), 'Invalid public login')
    return {'github_login': login}


def complete_nodes(connection):
    require(
        connection['pageInfo']['hasNextPage'] is False
        and type(connection['nodes']) is list
        and len(connection['nodes']) <= 100,
        'Incomplete public connection',
    )
    return connection['nodes']


def eligible(kind, row):
    if kind == 'issue':
        return any(label['name'] == 'textbook feedback' for label in complete_nodes(row['labels']))
    return row['category']['slug'] == 'q-a'


def comment_page(connection):
    nodes = connection['nodes']
    more = connection['pageInfo']['hasNextPage']
    require(type(nodes) is list and len(nodes) <= MAX_COMMENT_SAMPLE and type(more) is bool
            and (not more or len(nodes) == MAX_COMMENT_SAMPLE), 'Invalid comment page')
    return nodes, more


def comment_prefix(kind, row):
    roots, truncated = comment_page(row['comments'])
    sample = []
    for root in roots:
        group = [root]
        if kind == 'discussion':
            replies, more = comment_page(root['replies'])
            group.extend(replies)
            truncated |= more
        remaining = MAX_COMMENT_SAMPLE - len(sample)
        sample.extend(group[:remaining])
        if len(group) > remaining:
            truncated = True
            break
    ids = [comment['id'] for comment in sample]
    require(all(text(i, 200, False) for i in ids) and len(set(ids)) == len(ids), 'Invalid comment IDs')
    return sample, truncated


def read_comment_bodies(client, number, ids):
    # An entire thread can exceed the HTTP byte limit. Split only this read, before any writes.
    try:
        response, _ = client.request(GRAPHQL, 'POST', {'query': COMMENT_QUERY, 'variables': {'ids': ids}})
    except ResponseTooLarge:
        if len(ids) == 1:
            raise
        midpoint = len(ids) // 2
        return read_comment_bodies(client, number, ids[:midpoint]) + read_comment_bodies(client, number, ids[midpoint:])
    require(not response.get('errors'), 'Incomplete public comments')
    nodes = response['data']['nodes']
    require([c['id'] for c in nodes if c] == ids and len(nodes) == len(ids), 'Public comments changed')
    require(all(c['parent']['number'] == number and c['parent']['repository']['nameWithOwner'] == REPOSITORY
                for c in nodes), 'Public comment parent changed')
    return nodes


def reader_comments(comments):
    kept = []
    for comment in comments:
        actor = comment['author']
        require(
            type(comment['isMinimized']) is bool
            and comment['authorAssociation']
            in (
                'OWNER',
                'MEMBER',
                'COLLABORATOR',
                'CONTRIBUTOR',
                'FIRST_TIMER',
                'FIRST_TIME_CONTRIBUTOR',
                'MANNEQUIN',
                'NONE',
            ),
            'Invalid comment metadata',
        )
        if (
            comment['isMinimized']
            or comment['authorAssociation'] in ('OWNER', 'MEMBER', 'COLLABORATOR')
            or actor
            and actor['__typename'] == 'Bot'
        ):
            continue
        kept.append(
            {
                'id': comment['id'],
                'author': public_author(actor),
                'body': comment['body'],
                'created_at': comment['createdAt'],
            }
        )
    return kept


def public_snapshot(kind, row):
    result = identity(kind, row['number'])
    title, body = row['title'], row['body']
    author = public_author(row['author'])
    require(
        isinstance(body, str) and isinstance(title, str) and type(row['closed']) is bool,
        'Invalid public record',
    )
    listed = eligible(kind, row)
    comments, replies_truncated = comment_prefix(kind, row)
    if replies_truncated:
        result['replies_truncated'] = True
        print(f"Public feedback #{row['number']}: sampled first {MAX_COMMENT_SAMPLE} comments", file=sys.stderr)
    kept = reader_comments(comments)
    content = [
        title,
        body,
        author['github_login'],
        [[c['id'], c['author']['github_login'], c['body']] for c in kept],
    ]
    page = re.search(re.escape(PAGES) + r'/course/([\w-]{1,250}\.html)\b', body, re.ASCII)
    tag = re.search(r'\[([a-zA-Z0-9_-]{1,250})\]', title)
    result.update(
        kind='issue' if kind == 'issue' else 'question',
        status='closed' if row['closed'] else 'open' if listed else 'unlisted',
        title=title[:200],
        body=body[:6000],
        page=page[1] if page else tag[1] + '.html' if tag else '',
        source_sha256=hashlib.sha256(canonical(content)).hexdigest(),
        author=author,
        created_at=row['createdAt'],
        deleted_at=None,
        replies=[{**c, 'body': c['body'][:2000]} for c in kept[:50]],
        truncated=len(title) > 200
        or len(body) > 6000
        or len(kept) > 50
        or any(len(c['body']) > 2000 for c in kept),
    )
    # Retain the full-content hash even when base64 and the inert preview exceed the issue budget.
    while True:
        rendered = render_body(result)
        if len(rendered.encode()) <= MAX_BODY and len(canonical(rendered)) <= MAX_BODY:
            break
        result['truncated'] = True
        if result['replies']:
            result['replies'].pop()
        elif result['body']:
            result['body'] = result['body'][: len(result['body']) // 2]
        else:
            raise ValueError('Public metadata exceeds issue budget')
    return validate_snapshot(result)


def public_read(client, query, variables, lookup=None):
    response, _ = client.request(GRAPHQL, 'POST', {'query': query, 'variables': variables})
    repo = response['data']['repository']
    require(type(repo) is dict, 'Incomplete public response')
    errors = response.get('errors', [])
    if errors:
        require(
            lookup
            and repo[lookup] is None
            and len(errors) == 1
            and errors[0].get('type') == 'NOT_FOUND'
            and errors[0].get('path') == ['repository', lookup],
            'Unconfirmed public lookup',
        )
    elif lookup:
        require(repo[lookup] is not None, 'Unconfirmed public lookup')
    return repo


def listed_numbers(client):
    category = public_read(client, CATEGORY_QUERY, {})['discussionCategory']['id']
    require(text(category, 200, False), 'Missing Q&A category')
    listed = {}
    for name, query in LIST_QUERIES.items():
        variables = {'cursor': None}
        if name == 'discussions':
            variables['category'] = category
        seen = set()
        while True:
            page = public_read(client, query, variables)[name]
            require(type(page['nodes']) is list and len(page['nodes']) <= 100, 'Invalid public listing')
            for row in page['nodes']:
                number = row['number']
                identity(name[:-1], number)
                require(
                    number not in listed,
                    'Duplicate public listing',
                )
                listed[number] = name[:-1]
            info = page['pageInfo']
            if info['hasNextPage'] is False:
                break
            cursor = info['endCursor']
            require(
                info['hasNextPage'] is True
                and page['nodes']
                and text(cursor, 512, False)
                and cursor not in seen,
                'Incomplete public listing',
            )
            seen.add(cursor)
            variables['cursor'] = cursor
    return listed


def lookup_number(client, kind, number):
    variables = {'n': number}
    try:
        return public_read(client, LOOKUP_QUERIES[kind], variables, kind)[kind]
    except ResponseTooLarge:
        row = public_read(client, LOOKUP_IDS_QUERIES[kind], variables, kind)[kind]
    if row is not None:
        require(row['number'] == number, 'Public lookup number mismatch')
        sample, _ = comment_prefix(kind, row)
        if sample:
            nodes = read_comment_bodies(client, number, [c['id'] for c in sample])
            for comment, node in zip(sample, nodes):
                comment.update(node)
    return row


def public_sources(client, mirrors):
    """Recheck only the specified mirrors for the maintainer resolution command."""
    selected = {mirror['number'] for mirror in mirrors if mirror['schema_version'] == 2}
    listed = {number: kind for number, kind in listed_numbers(client).items() if number in selected}
    return collect_sources(client, mirrors, listed)


def source_index(mirrors, listed):
    known = {}
    sources = {}
    for mirror in mirrors:
        if mirror['schema_version'] != 2:
            continue
        if mirror['deleted_at'] and mirror['number'] not in listed:
            sources[mirror['id']] = mirror
        else:
            known[mirror['number']] = mirror['source'].removeprefix('public-')
    return known, sources


def read_source(client, number, kind, listed, known):
    row = lookup_number(client, kind, number)
    if row is None and not listed:
        other = 'discussion' if kind == 'issue' else 'issue'
        row = lookup_number(client, other, number)
        if row is not None:
            kind = other
    if row is None:
        require(not listed, 'Listed source disappeared')
        return dict(identity(kind, number), status='missing', deleted_at='source-missing', replies=[])
    require(row['number'] == number, 'Public lookup number mismatch')
    require(known or eligible(kind, row), 'Public listing changed')
    return public_snapshot(kind, row)


def collect_sources(client, mirrors, listed, *, bounded=None):
    known, sources = source_index(mirrors, listed)
    numbers = known | listed
    order = sorted(numbers) if bounded is not None else numbers
    for number in order:
        try:
            value = read_source(bounded or client, number, numbers[number], number in listed, number in known)
        except ScanBudgetExhausted:
            if bounded is None:
                raise
            break
        sources[value['id']] = value
    return sources


class ScanBudgetExhausted(Exception):
    pass


class BoundedReads:
    def __init__(self, client, limit):
        self.client, self.limit = client, limit
        self.exhausted = False

    def request(self, *args):
        if self.client.requests >= self.limit:
            self.exhausted = True
            raise ScanBudgetExhausted()
        return self.client.request(*args)


def scan_checkpoint(issues):
    rows = [row for row in issues if bot_issue(row) and row.get('title') == SCAN_TITLE]
    require(len(rows) <= 1, 'Duplicate feedback scan cursor')
    if not rows:
        return None, {'mirror': 0, 'lifecycle': 0}
    row = rows[0]
    body = row.get('body') or ''
    require(body.startswith(SCAN_MARKER), 'Invalid feedback scan cursor')
    cursors = load_json(body[len(SCAN_MARKER):])
    require(type(cursors) is dict and set(cursors) == {'mirror', 'lifecycle'}
            and all(type(value) is int and 0 <= value < 2**31 for value in cursors.values()),
            'Invalid feedback scan cursor')
    require(type(row.get('number')) is int and row['number'] > 0, 'Invalid feedback scan cursor issue')
    return row['number'], cursors


def record_checkpoint(client, issue, cursors, step, number):
    if getattr(client, 'dry_run', False) or (issue is not None and number == cursors[step]):
        return 0
    body = SCAN_MARKER + canonical({**cursors, step: number}).decode()
    if issue is None:
        client.request(API + '/issues', 'POST', {'title': SCAN_TITLE, 'body': body, 'labels': []})
    else:
        client.request(API + f'/issues/{issue}', 'PATCH', {'body': body})
    return 1


def rotating_window(numbers, cursor, size):
    ordered = sorted(numbers)
    return ([number for number in ordered if number > cursor]
            + [number for number in ordered if number <= cursor])[:size]


def list_issues(client):
    result = []
    # Scan all issues, including closed and manually unlabelled mirrors; no search-index lag.
    page_size = 100
    smaller = {100: 50, 50: 25, 25: 5, 5: 1}
    while True:
        require(client.requests < MAX_REQUESTS, 'Private issue listing exceeded request budget')
        query = urlencode({'state': 'all', 'sort': 'created', 'direction': 'asc',
                           'per_page': page_size, 'page': len(result) // page_size + 1})
        try:
            issues, _ = client.request(API + '/issues?' + query)
        except ResponseTooLarge:
            if page_size == 1:
                raise
            page_size = smaller[page_size]
            continue
        require(type(issues) is list and len(issues) <= page_size, 'Invalid GitHub issue page')
        result.extend(issues)
        if len(issues) < page_size:
            return result


def bot_issue(issue):
    return not issue.get('pull_request') and issue.get('user', {}).get('login') == BOT and issue.get('user', {}).get('type') == 'Bot'


def ensure_label(client):
    try:
        client.request(API + '/labels/' + LABEL)
    except HTTPError as error:
        if error.code != 404:
            raise
        client.request(API + '/labels', 'POST', {'name': LABEL, 'color': '537A5A', 'description': 'Mirrored public textbook reader feedback'})


# Frozen bot snapshots of the three retired repository issues. Their issue numbers
# identify unrelated conversations here; never rebind them to a new source.
ARCHIVED_IDS = {
    'd76bb46d-d7bc-5269-9f29-af3bb095b983',
    'fa69e517-6b1b-5625-801f-4ce5c156bc30',
    'fd9349ed-f72e-5cc2-9398-1d8d33122b90',
}


def mirror_index(issues):
    mirrors = {}
    for issue in issues:
        marker = MARKER.search(issue.get('body') or '')
        if not bot_issue(issue) or not marker or marker[1] in ARCHIVED_IDS:
            continue
        snapshot = parse_issue(issue['body'])
        require(snapshot['id'] not in mirrors, 'Duplicate bot mirror; no writes made')
        require(type(issue.get('number')) is int and issue['number'] > 0, 'Invalid issue number')
        mirrors[snapshot['id']] = issue
    return mirrors


def synchronize(client):
    issues = list_issues(client)
    mirrors = mirror_index(issues)
    previous = [parse_issue(i['body']) for i in mirrors.values()]
    listed = listed_numbers(client)
    known, tombstones = source_index(previous, listed)
    checkpoint, cursors = scan_checkpoint(issues)
    if checkpoint is not None and not (known or listed):
        return apply_public_snapshots(client, tombstones.values(), mirrors, previous)
    # Reserve requests for a label lookup/create, up to 50 new mirrors, and the checkpoint.
    reader = BoundedReads(client, MAX_REQUESTS - MAX_NEW_MIRRORS - 3)
    if checkpoint is not None or len(known | listed) > FULL_SCAN_THREADS:
        snapshots = collect_window(reader, listed, known, cursors['mirror'])
    else:
        snapshots = collect_sources(client, previous, listed, bounded=reader)
        if not reader.exhausted:
            return apply_public_snapshots(client, snapshots.values(), mirrors, previous)
    return apply_window(client, mirrors, previous, listed, known, snapshots, checkpoint, cursors)


def apply_public_snapshots(client, snapshots, mirrors, previous, **options):
    legacy_ids = {s['id'] for s in previous if s['schema_version'] == 1}
    require(not any(s['schema_version'] == 2 and s['id'] in legacy_ids for s in snapshots), 'Public identity collides with archived mirror')
    return apply_snapshots(client, snapshots, mirrors, **options)


def collect_window(reader, listed, known, cursor):
    new = sorted(listed.keys() - known.keys())[:MAX_NEW_MIRRORS]
    existing = rotating_window(known, cursor, EXISTING_WINDOW)
    snapshots = {}
    for number in new + existing:
        try:
            value = read_source(reader, number, listed.get(number) or known[number], number in listed, number in known)
        except ScanBudgetExhausted:
            break
        snapshots[value['id']] = value
    return snapshots


def apply_window(client, mirrors, previous, listed, known, snapshots, checkpoint, cursors):
    existing = [value for value in snapshots.values() if value['number'] in known]
    new = listed.keys() - known.keys()
    read_new = sum(value['number'] in new for value in snapshots.values())
    require(existing or read_new, 'Insufficient budget to read the next feedback source')
    needed_updates = {
        value['number']: mirrors[value['id']]['number'] for value in existing
        if parse_issue(mirrors[value['id']]['body']) != value
    }
    result = apply_public_snapshots(client, snapshots.values(), mirrors, previous, reserve=1, prioritize_creates=True)
    # Advance past validated sources only after their changes have been applied.
    applied = set(result['issues'])
    last = cursors['mirror']
    for value in existing:
        number = value['number']
        if number in needed_updates and needed_updates[number] not in applied:
            break
        last = number
    result['checkpoint_writes'] = record_checkpoint(client, checkpoint, cursors, 'mirror', last)
    result['deferred_creates'] += len(new) - read_new
    result['unscanned_existing'] = len(known) - len(existing)
    return result


def apply_snapshots(client, snapshots, mirrors, *, reserve=0, prioritize_creates=False):
    # Do not resurrect a previously deleted, never-mirrored test/note as a new
    # issue. Existing mirrors still receive tombstones; live replies survive.
    snapshots = [item for item in snapshots if not item.get('deleted_at')
                 or item['id'] in mirrors
                 or any(not reply.get('deleted_at') for reply in item['replies'])]
    updates = []
    creates = []
    for snapshot in snapshots:
        body = render(snapshot)  # Validate every outgoing record before any GitHub write.
        issue = mirrors.get(snapshot['id'])
        if issue is None:
            creates.append(('create', snapshot, body, None))
        elif canonical(parse_issue(issue['body'])) != canonical(snapshot):
            start, end, _ = region(issue['body'])
            require(len((issue['body'][:start] + body + issue['body'][end:]).encode('utf-8')) <= MAX_BODY, 'Updated issue body exceeds limit')
            updates.append(('update', snapshot, body, issue['number']))
    if not prioritize_creates:
        updates.sort(key=lambda plan: plan[1].get('number', 0))
        creates.sort(key=lambda plan: plan[1].get('number', 0))
    # Each update needs a fresh GET and a PATCH. Creations also share one label check/create.
    available = MAX_REQUESTS - client.requests - reserve
    require(available >= 0, 'Insufficient request budget; no writes made')
    reserved_creates = min(len(creates), MAX_NEW_MIRRORS) + 2 if prioritize_creates and creates else 0
    update_count = min(len(updates), MAX_UPDATED_MIRRORS, max(0, available - reserved_creates) // 2)
    create_count = min(len(creates), MAX_NEW_MIRRORS, max(0, available - 2 * update_count - 2))
    counts = {'created': 0, 'updated': 0, 'checkpoint_writes': 0, 'unchanged': len(snapshots) - len(updates) - len(creates),
              'issues': [], 'deferred_updates': len(updates) - update_count,
              'deferred_creates': len(creates) - create_count}
    updates, creates = updates[:update_count], creates[:create_count]
    plans = creates + updates if prioritize_creates else updates + creates
    if getattr(client, 'dry_run', False):
        return dict(counts, planned=len(plans), legacy_mirrors=sum(parse_issue(i['body'])['schema_version']==1 for i in mirrors.values()))
    if any(operation == 'create' for operation, _, _, _ in plans):
        ensure_label(client)
    for operation, snapshot, body, number in plans:
        if operation == 'create':
            kind = snapshot.get('kind', 'deleted')
            title = '[Reader ' + kind + '] ' + snapshot.get('page', snapshot['id'])
            if snapshot['schema_version'] == 2:
                title = f"[Reader {kind}] public #{snapshot['number']}"
            created, _ = client.request(API + '/issues', 'POST', {'title': title, 'body': body, 'labels': [LABEL]})
            number = created.get('number')
            require(type(number) is int and number > 0, 'GitHub did not return an issue number')
            counts['created'] += 1
        else:
            latest, _ = client.request(API + '/issues/' + str(number))
            require(bot_issue(latest), 'Mirror author changed; refusing update')
            start, end, previous = region(latest.get('body'))
            require(previous['id'] == snapshot['id'], 'Mirror identity changed; refusing update')
            labels = [label['name'] for label in latest.get('labels', [])]
            update: dict[str, object] = {}
            managed = {'feedback:applied', 'feedback:source-deleted'}.intersection(labels)
            if managed and latest.get('state') == 'closed' and not snapshot.get('deleted_at'):
                # Quoted reader text is HTML-escaped. Inspect only the bot envelope.
                pending = PENDING_REVIEW in latest['body'][start:end]
                if pending or fingerprint(previous) != fingerprint(snapshot):
                    if snapshot['schema_version'] == 1 or snapshot['status'] == 'open':
                        other_labels = [name for name in labels if not name.startswith('feedback:')]
                        update.update(state='open', labels=other_labels + ['feedback:needs-review'])
                    else:
                        body = body.replace(SNAPSHOT_NOTICE, PENDING_REVIEW, 1)
            replacement = latest['body'][:start] + body + latest['body'][end:]
            require(len(replacement.encode('utf-8')) <= MAX_BODY, 'Updated issue body exceeds limit')
            # GitHub issues reject conditional PATCH (HTTP 400). The fresh GET
            # above preserves human text as observed immediately before writing;
            # the API provides no atomic compare-and-swap for the issue body.
            update['body'] = replacement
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
        client = Client(token, dry_run='--dry-run' in sys.argv[1:])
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
    if sys.argv[1:] not in ([], ['--dry-run']):
        raise SystemExit('Expected optional --dry-run')
    raise SystemExit(main())
