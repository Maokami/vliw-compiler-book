"""Prepare accepted team proposals as reviewable source changes.

Only unique quotes contained in a single HTML text node are replaced
automatically. Cross-markup and outdated selections require an author's review.
"""
import argparse
import difflib
import html
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PAGE = re.compile(r'(?:index|ch\d{2}-[a-z-]+|ap[A-Z]-[a-z-]+|14-lab|references|cheatsheet)\.html')


def replace_quote(source, exact, replacement):
    article = re.search(r'<article\b[^>]*>(.*?)</article>', source, re.S)
    if not article or not exact or len(replacement) > 6000:
        raise ValueError('Invalid source or proposal')
    # Work only on actual text between tags; escape proposed markup as text.
    matches = []
    for token in re.finditer(r'>([^<>]+)<', article.group()):
        text = html.unescape(token.group(1))
        if exact in text:
            matches.extend((token, text) for _ in range(text.count(exact)))
    if len(matches) != 1:
        raise ValueError('Quote changed, ambiguous, or spans inline markup; manual review required')
    token, text = matches[0]
    start, end = article.start() + token.start(1), article.start() + token.end(1)
    return source[:start] + html.escape(text.replace(exact, replacement, 1), quote=False) + source[end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('export', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--accept', action='append', default=[], help='Proposal ID explicitly selected after review; repeat for multiple proposals')
    args = parser.parse_args()
    if args.apply and not args.accept:
        parser.error('--apply requires at least one explicitly reviewed --accept ID')
    exported = json.loads(args.export.read_text())
    log = ROOT / 'docs/applied-proposals.json'
    applied = json.loads(log.read_text()) if log.exists() else []
    known = {p['id'] for p in applied}
    originals, proposed, pending = {}, {}, []
    selected = [p for p in exported['proposals'] if p['id'] in args.accept]
    if set(args.accept) - {p['id'] for p in selected}:
        raise ValueError('Selected proposal ID not present in export')
    for item in selected:
        if item['id'] in known:
            continue
        if item.get('kind') != 'proposal' or item.get('status') not in {'open', 'accepted'} or not PAGE.fullmatch(item['page']):
            raise ValueError('Only reviewed proposals for known textbook pages are allowed')
        name = item['page']; path = ROOT / 'course' / name
        source = proposed.get(name, path.read_text())
        originals.setdefault(name, path.read_text())
        try:
            proposed[name] = replace_quote(source, item['anchor']['exact'], item['replacement'])
        except ValueError as error:
            pending.append({'id': item['id'], 'page': name, 'reason': str(error)})
    review = ROOT / 'build/proposal-review'; review.mkdir(parents=True, exist_ok=True)
    for name, source in proposed.items():
        (review / (name + '.patch')).write_text(''.join(difflib.unified_diff(originals[name].splitlines(True), source.splitlines(True), fromfile='course/' + name, tofile='course/' + name)))
    report = {'available': [{'id': p['id'], 'page': p['page'], 'reason': p['body']} for p in exported['proposals']], 'changed': sorted(proposed), 'manual_review': pending, 'applied': False}
    if args.apply and not pending:
        for name, source in proposed.items():
            (ROOT / 'course' / name).write_text(source)
        applied.extend({'id': p['id'], 'page': p['page'], 'revision': p['revision']} for p in selected if p['id'] not in known)
        log.write_text(json.dumps(applied, ensure_ascii=False, indent=2) + '\n')
        report['applied'] = True
    (review / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if pending else 0


if __name__ == '__main__':
    raise SystemExit(main())
