"""Import an exported textbook Artifact using a reviewed three-way merge.

Only chapter articles and named, unadapted assets are imported. The Artifact's
router, hosting wrapper and transformed course.js never replace the website.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ARTICLE = re.compile(r'<article\b[^>]*>.*?</article>', re.S)
PAGE = re.compile(r'(?:index|glossary|ch\d{2}-[a-z-]+|ap[A-Z]-[a-z-]+|references|cheatsheet)\.html')
ADAPTED = {'course.js', 'w-reservation.js', 'cite-index.js'}
RETIRED_PAGES = {'14-lab.html', 'apD-code.html'}


def extract(path):
    raw = path.read_bytes()
    text = raw.decode('utf-8')
    files = {}
    for name, body in re.findall(r'<template id="template-([^"]+)">(.*?)</template>', text, re.S):
        if (not PAGE.fullmatch(name) and name not in RETIRED_PAGES) or name in files:
            raise ValueError(f'Unexpected or duplicate page: {name}')
        articles = ARTICLE.findall(body)
        if len(articles) != 1:
            raise ValueError(f'Expected one article: {name}')
        files[name] = articles[0]
    if len(files) < 12 or 'ch03-contract.html' not in files:
        raise ValueError('Not a chapter-routed VLIW textbook HTML export')
    for tag in ('style', 'script'):
        for name, body in re.findall(r'<' + tag + r' data-source="([^"]+)">(.*?)</' + tag + '>', text, re.S):
            if not re.fullmatch(r'[a-z][a-z0-9-]*\.(?:css|js)', name):
                raise ValueError(f'Unexpected asset: {name}')
            files['assets/' + name] = body.strip('\n') + '\n'
    return {'sha256': hashlib.sha256(raw).hexdigest(), 'files': files}


def merge(current, base, incoming):
    if current == base or current == incoming:
        return incoming, False
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp) / n for n in ('current', 'base', 'artifact')]
        for path, content in zip(paths, (current, base, incoming)):
            path.write_text(content)
        proc = subprocess.run(['git', 'merge-file', '-p', '--diff3', *map(str, paths)],
                              capture_output=True, text=True)
        if proc.returncode < 0 or proc.returncode > 127:
            raise RuntimeError(proc.stderr)
        return proc.stdout, proc.returncode != 0


def prepare(root, baseline, incoming):
    changes, conflicts = {}, []
    for name, new in incoming['files'].items():
        old = baseline['files'].get(name)
        if name in RETIRED_PAGES:
            # Old exports may retain these pages, but retired routes never return.
            if old != new:
                conflicts.append('retired:' + name)
            continue
        if old == new:
            continue
        target = root / 'course' / name
        if old is None or not target.is_file() or Path(name).name in ADAPTED:
            conflicts.append(name)
            continue
        original = target.read_text()
        if name.endswith('.html'):
            found = ARTICLE.search(original)
            if not found:
                raise ValueError(f'No article in {name}')
            merged, conflict = merge(found.group(), old, new)
            result = original[:found.start()] + merged + original[found.end():]
        else:
            result, conflict = merge(original, old, new)
        changes[name] = (original, result)
        if conflict:
            conflicts.append(name)
    missing = sorted(set(baseline['files']) - set(incoming['files']) - RETIRED_PAGES)
    conflicts.extend('deleted:' + n for n in missing)
    return changes, conflicts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path, help='Native HTML export from the Artifact menu')
    parser.add_argument('--baseline', type=Path, help='First import: last shared HTML export')
    parser.add_argument('--apply', action='store_true', help='Apply only when every file merges cleanly')
    parser.add_argument('--resolved', type=Path, help='Directory of manually resolved conflict files')
    parser.add_argument('--record-baseline', action='store_true', help='After publishing a Git export to the Artifact, record that exact export as the common base')
    args = parser.parse_args()
    state = ROOT / '.sync/artifact-base.json'
    if args.record_baseline:
        if args.apply or args.baseline or args.resolved:
            parser.error('--record-baseline cannot be combined with import options')
        incoming = extract(args.html)
        state.write_text(json.dumps(incoming, ensure_ascii=False, indent=2) + '\n')
        print('Recorded common base: ' + incoming['sha256'])
        return 0
    baseline = extract(args.baseline) if args.baseline else json.loads(state.read_text())
    incoming = extract(args.html)
    changes, conflicts = prepare(ROOT, baseline, incoming)
    if args.resolved:
        for name in list(conflicts):
            resolved = args.resolved / name
            if name not in changes or not resolved.is_file():
                continue
            text = resolved.read_text()
            if re.search(r'^(?:<<<<<<<|=======|>>>>>>>|\|{7})', text, re.M):
                raise ValueError(f'Unresolved markers: {name}')
            changes[name] = (changes[name][0], text)
            conflicts.remove(name)
    review = ROOT / 'build/import-review'
    review.mkdir(parents=True, exist_ok=True)
    for name, (old, new) in changes.items():
        output = review / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(new)
        (output.with_suffix(output.suffix + '.patch')).write_text(''.join(
            difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                 fromfile='course/' + name, tofile='course/' + name)))
    report = {'baseline_sha256': baseline['sha256'], 'incoming_sha256': incoming['sha256'],
              'changed': sorted(changes), 'conflicts': conflicts, 'applied': False}
    if args.apply and not conflicts:
        # No chapter is written until all merges have succeeded.
        for name, (_, new) in changes.items():
            (ROOT / 'course' / name).write_text(new)
        state.parent.mkdir(exist_ok=True)
        state.write_text(json.dumps(incoming, ensure_ascii=False, indent=2) + '\n')
        report['applied'] = True
    (review / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if conflicts else 0


if __name__ == '__main__':
    raise SystemExit(main())
