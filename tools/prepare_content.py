"""Build a public, versioned HTML corpus without changing chapter source."""
from pathlib import Path
from html.parser import HTMLParser
import hashlib
import html
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def public_asset(path):
    relative = path.relative_to(ROOT / 'course')
    if {'tools', 'tests'} & set(relative.parts):
        return False
    return path.suffix in ('.html', '.js', '.css', '.svg') or (
        relative.parts[:2] == ('labs', 'hexagon21')
        and path.suffix in ('.c', '.py', '.ll', '.mir', '.s', '.yaml', '.json'))


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip -= 1

    def handle_data(self, text):
        if not self.skip:
            self.parts.append(text)


def plain(source):
    parser = Text()
    parser.feed(source)
    return re.sub(r'\s+', ' ', ''.join(parser.parts)).strip()


def main():
    assets, corpus = {}, []
    digest = hashlib.sha256()
    for path in sorted((ROOT / 'course').rglob('*')):
        if not path.is_file() or not public_asset(path):
            continue
        digest.update(str(path.relative_to(ROOT)).encode() + path.read_bytes())
    revision = digest.hexdigest()
    # Public site entry points. The retired toy implementation stays removed;
    # the Hexagon lab publishes only its explicitly scoped source/text records.
    for path in (ROOT / 'public').rglob('*'):
        if path.is_file():
            assets['/' + str(path.relative_to(ROOT / 'public'))] = path.read_text()
    for path in sorted((ROOT / 'course').rglob('*')):
        if not path.is_file() or not public_asset(path):
            continue
        source = path.read_text()
        name = str(path.relative_to(ROOT / 'course'))
        if path.suffix == '.html':
            if re.search(r'carmen|hyperaccel|bertha|confluence|atlassian|/Users/', source, re.I):
                raise ValueError(f'Non-public material in {name}')
            article = re.search(r'<article\b[^>]*>(.*?)</article>', source, re.S)
            if article:
                title = plain(re.search(r'<title>(.*?)</title>', source, re.S).group(1))
                sections = re.split(r'(?=<h2\b)', article.group(1))
                for section in sections:
                    heading = re.search(r'<h2\b[^>]*id="([^"]+)"[^>]*>(.*?)</h2>', section, re.S)
                    text = plain(section)
                    # Bounded overlapping excerpts keep AI requests independent
                    # of chapter size while retaining a link to the section.
                    for offset in range(0, len(text), 1800):
                        corpus.append({'page': name, 'section': heading.group(1) if heading else '',
                                       'title': title, 'text': text[offset:offset + 2400]})
                source = source.replace('</head>', '<meta name="book-revision" content="' + revision + '">'
                    '<link rel="stylesheet" href="/collab/collab.css">'
                    '<script type="module" src="/collab/client.js"></script></head>', 1)
        assets['/course/' + name] = source
    build = ROOT / 'build'
    build.mkdir(exist_ok=True)
    (build / 'assets.json').write_text(json.dumps(assets, ensure_ascii=False))
    (build / 'corpus.json').write_text(json.dumps({'revision': revision, 'sections': corpus}, ensure_ascii=False))
    print(f'Content: {len(assets)} assets, {len(corpus)} excerpts, revision {revision[:12]}')


if __name__ == '__main__':
    main()
