# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.65.0", "pypdf==7.4.2"]
# ///
"""2-Pass A4 PDF builder for the VLIW Compiler Textbook (build/pages).

Produces:
  - vliw-book-ko.pdf     (Full textbook: Cover + Contents + Parts 1-5 + Appendices A & B + Reference)
  - vliw-part1-ko.pdf    (제1부 · 기계: 1-3장)
  - vliw-part2-ko.pdf    (제2부 · 블록과 루프: 4-7장)
  - vliw-part3-ko.pdf    (제3부 · 일반 VLIW 확장: 8-11장)
  - vliw-part4-ko.pdf    (제4부 · 가속기: 12-13장)
  - vliw-part5-ko.pdf    (제5부 · 신뢰와 현재: 14-15장)
  - vliw-appendix-ko.pdf (부록 A·B · 한 장 요약 · 용어집)
"""
import argparse
import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from html import escape
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_SITE = "https://maokami.github.io/vliw-compiler-book"
BOOK_TITLE = "VLIW 컴파일러 교재"
VOLUMES = ("full", "part1", "part2", "part3", "part4", "part5", "appendix")

PART_SPEC = (
    ("part1", "제1부 · 기계", (
        (1, "ch01-ilp.html", "1장"),
        (2, "ch02-machine.html", "2장"),
        (3, "ch03-contract.html", "3장"),
    )),
    ("part2", "제2부 · 블록과 루프", (
        (4, "ch04-deps.html", "4장"),
        (5, "ch05-list.html", "5장"),
        (6, "ch06-modulo.html", "6장"),
        (7, "ch07-registers.html", "7장"),
    )),
    ("part3", "제3부 · 일반 VLIW 확장", (
        (8, "ch08-regions.html", "8장"),
        (9, "ch09-loops.html", "9장"),
        (10, "ch10-clusters.html", "10장"),
        (11, "ch11-isa.html", "11장"),
    )),
    ("part4", "제4부 · 가속기", (
        (12, "ch12-tiles.html", "12장"),
        (13, "ch13-async.html", "13장"),
    )),
    ("part5", "제5부 · 신뢰와 현재", (
        (14, "ch14-trust.html", "14장"),
        (15, "ch15-sota.html", "15장"),
    )),
    ("appendix", "부록 및 참고", (
        ("A", "apA-walkthrough.html", "부록 A"),
        ("B", "apB-hexagon.html", "부록 B"),
        ("cheatsheet", "cheatsheet.html", "참고"),
        ("glossary", "glossary.html", "참고"),
    )),
)

FULL_ONLY_SUPPLEMENTS = (
    ("references", "references.html", "참고"),
)

CSS = """
:root { color-scheme: light; }
@page {
  size: A4;
  margin: 18mm 20mm 19mm;
  @bottom-left {
    content: 'VLIW 컴파일러 교재';
    font: 8pt "Pretendard", "Noto Sans CJK KR", sans-serif;
    color: #475569;
  }
  @bottom-right {
    content: counter(page);
    font: 9pt "Pretendard", "Noto Sans CJK KR", sans-serif;
    color: #253650;
  }
}
html, body {
  padding: 0 !important;
  margin: 0 !important;
  height: auto !important;
  display: block !important;
  position: static !important;
  overflow: visible !important;
  min-width: 0 !important;
  background: #ffffff !important;
}
body {
  width: 170mm !important;
  max-width: 170mm !important;
  color: #18202b;
  font: 10.5pt/1.56 "Noto Serif CJK KR", Georgia, "Times New Roman", serif !important;
  word-break: keep-all;
  overflow-wrap: break-word;
}
.print-chapter, .print-front {
  margin: 0;
  padding: 0;
  width: 100%;
  max-width: none;
  display: block;
  position: static;
}
.print-chapter + .print-chapter,
.print-front + .print-chapter,
.print-front + .print-front {
  break-before: page;
}
.print-chapter p, .print-front p {
  margin: 0 0 7.5pt;
  orphans: 3;
  widows: 3;
}
.print-chapter h1, .print-chapter h2, .print-chapter h3,
.print-front h1, .print-front h2 {
  display: block;
  font-family: "Pretendard", "Noto Sans CJK KR", sans-serif;
  text-wrap: balance;
  break-after: avoid-page;
  color: #142c3d;
  line-height: 1.22;
  border: 0;
  padding: 0;
  margin: 14pt 0 6pt;
}
.print-chapter h1, .print-front h1 {
  font-size: 22pt;
  margin: 0 0 11pt;
}
.print-chapter h2, .print-front h2 {
  font-size: 15pt;
}
.print-chapter h3 {
  font-size: 12pt;
}
.print-chapter .chapter-no, .print-front .chapter-no {
  font: 700 9.5pt/1.15 "Pretendard", "Noto Sans CJK KR", sans-serif;
  color: #435d6e;
  margin: 0 0 5pt;
  break-after: avoid-page;
}
.print-chapter pre, .print-chapter pre code, .print-chapter .math, .print-chapter .af-math {
  white-space: pre-wrap !important;
  overflow-wrap: anywhere !important;
  max-width: 100% !important;
  overflow: visible !important;
}
.print-chapter pre {
  background: #f3f5f7 !important;
  padding: 6pt 8pt !important;
  margin: 5pt 0 8pt !important;
  border: 0 !important;
  border-left: 2pt solid #8596a0 !important;
  font-size: 8.5pt;
  line-height: 1.44;
}
.print-chapter table {
  border-collapse: collapse;
  width: 100%;
  font-size: 8.8pt;
  line-height: 1.42;
}
.print-chapter table th, .print-chapter table td {
  padding: 3pt 4.5pt;
  vertical-align: top;
  white-space: normal !important;
  min-width: 0 !important;
}
.print-chapter tr, .print-chapter figure, .print-chapter .annotated-formula {
  break-inside: avoid;
}
.print-chapter figure.frames {
  break-inside: auto;
}
.print-chapter figure.frames > .frame {
  display: block !important;
  break-inside: avoid;
  padding: 5pt 0 7pt;
  border-bottom: .4pt dashed #d3dadc;
}
.print-chapter figure.frames > .frame:last-of-type {
  border-bottom: 0;
}
.print-chapter .print-frame-caption {
  margin-top: 3.5pt;
  font: 8.6pt/1.42 "Pretendard", "Noto Sans CJK KR", sans-serif;
  color: #364a58;
}
.print-chapter .print-frame-step {
  font-variant-numeric: tabular-nums;
  color: #142c3d;
}
.print-chapter svg, .print-front svg {
  max-width: 100% !important;
  min-width: 0 !important;
  height: auto !important;
}
.print-front .contents {
  list-style: none;
  margin: 10pt 0 0;
  padding: 0;
}
.print-front .contents li {
  break-inside: avoid;
  margin: 0;
  padding: 3pt 0;
  border-bottom: .4pt solid #d3dadc;
}
.print-front .contents a {
  display: flex;
  gap: 8pt;
  text-decoration: none;
  color: inherit;
}
.print-front .contents .folio {
  margin-left: auto;
  flex: 0 0 5ch;
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: #466373;
}
.print-contents h2 { break-after: avoid-page; }
.print-section-destination {
  position: absolute;
  display: inline-block;
  width: 1px;
  height: 1px;
}
"""

EXTRACT = r"""
({key, label, cover}) => {
  const original = document.querySelector('main article.content.book, main article');
  if (!original) throw Error('Missing printable body: ' + location.pathname);
  const article = document.createElement(cover ? 'section' : 'article');
  article.className = cover ? 'print-front' : 'print-chapter';
  article.id = 'print-' + key;
  article.append(original.cloneNode(true));

  article.querySelectorAll(
    '.reader-tools,.study,.vliw-reader-bar,.reader-jumps,.widget,[data-widget],' +
    '[data-reservation-demo],.pager,.pdf-banner,.diagram-hint,.frame-bar,.frame-caption,' +
    '.reading-time,.reader-resume,.reader-local-receipt,.pl-note-badge,' +
    '.passage-actions,.passage-gutter-actions,.term-popover,.xref-preview,' +
    'nav,script'
  ).forEach(el => el.remove());
  for (const details of article.querySelectorAll('details')) details.open = true;
  for (const fig of article.querySelectorAll('figure.frames')) {
    const frames = Array.from(fig.querySelectorAll(':scope > .frame'));
    frames.forEach((frame, index) => {
      frame.hidden = false;
      frame.style.removeProperty('display');
      const captionText = (frame.getAttribute('data-caption') || '').trim();
      if (captionText && !frame.querySelector(':scope > .print-frame-caption')) {
        const cap = document.createElement('div');
        cap.className = 'print-frame-caption';
        if (!/^\d+\s*\/\s*\d+\b/.test(captionText)) {
          const step = document.createElement('strong');
          step.className = 'print-frame-step';
          step.textContent = `${index + 1} / ${frames.length}`;
          cap.append(step, ' · ', captionText);
        } else {
          cap.textContent = captionText;
        }
        frame.append(cap);
      }
    });
  }

  const heading = article.querySelector('h1');
  if (!heading) throw Error('Missing printable heading: ' + location.pathname);
  if (label && !article.querySelector('.chapter-no')) {
    const number = document.createElement('div');
    number.className = 'chapter-no';
    number.textContent = label;
    heading.before(number);
  }

  const ids = Object.create(null);
  for (const [index, el] of Array.from(article.querySelectorAll('[id]')).entries()) {
    const originalId = el.id;
    el.id = article.id + '-id-' + index;
    ids[originalId] ??= el.id;
  }
  const idReferences = new Set([
    'aria-labelledby', 'aria-describedby', 'aria-controls', 'aria-details', 'aria-owns',
    'aria-activedescendant', 'aria-errormessage', 'for', 'headers', 'list'
  ]);
  const rebase = value => new URL(value, document.baseURI).href;
  const svgRefs = value => value.replace(
    /url\(\s*['"]?#([^)'"]+)['"]?\s*\)/g,
    (match, id) => ids[id] ? 'url(#' + ids[id] + ')' : match
  );
  for (const el of article.querySelectorAll('*')) {
    for (const attr of el.attributes) {
      if (idReferences.has(attr.name)) {
        attr.value = attr.value.split(/\s+/).map(id => ids[id] || id).join(' ');
      } else if (['href', 'xlink:href'].includes(attr.name) && el.localName !== 'a') {
        const value = attr.value;
        attr.value = value.startsWith('#') ? '#' + (ids[value.slice(1)] || value.slice(1)) : rebase(value);
      } else if (['src', 'poster'].includes(attr.name)) {
        attr.value = rebase(attr.value);
      } else if (attr.name !== 'href') {
        attr.value = svgRefs(attr.value);
      }
    }
  }
  for (const style of article.querySelectorAll('svg style')) {
    style.textContent = svgRefs(style.textContent || '');
  }

  const links = Array.from(article.querySelectorAll('a[href]'), a => {
    const href = a.getAttribute('href') || '';
    return href.startsWith('#') ? new URL(href, location.href).href : rebase(href);
  });
  const sections = Array.from(article.querySelectorAll('h2'), (section, index) => {
    section.id ||= article.id + '-section-' + index;
    const title = section.textContent.trim();
    const link = document.createElement('a');
    link.href = '#' + section.id;
    link.className = 'print-section-destination';
    link.setAttribute('aria-hidden', 'true');
    link.tabIndex = -1;
    section.append(link);
    return [title, section.id];
  });
  return {
    title: heading.textContent.trim(),
    markup: article.outerHTML,
    ids,
    links,
    sections,
    styles: Array.from(document.querySelectorAll('link[rel=stylesheet]'), el => el.href)
  };
}
"""

FIT = """
async () => {
  await document.fonts.ready;
  for (const box of document.querySelectorAll('.print-chapter table, .print-chapter .math, .print-chapter .af-math')) {
    const host = box.closest('.print-chapter');
    if (!host) continue;
    const w = box.scrollWidth || box.getBoundingClientRect().width;
    if (w > host.clientWidth + 2) {
      const ratio = Math.max(0.58, (host.clientWidth / w) * 0.98);
      box.style.fontSize = (ratio * 100).toFixed(1) + '%';
    }
  }
  await document.fonts.ready;
}
"""


@dataclass(frozen=True)
class Source:
    path: str
    key: str
    label: str = ""

    @property
    def anchor(self) -> str:
        return "print-" + self.key


@dataclass(frozen=True)
class Article:
    source: Source
    title: str
    markup: str
    ids: dict[str, str]
    links: list[str]
    sections: list[tuple[str, str]]
    styles: list[str]


def publication_groups(volume: str, smoke: int | None = None) -> list[tuple[str, list[Source]]]:
    """Return ordered part headings and their printable source pages."""
    groups: list[tuple[str, list[Source]]] = []
    for vol_key, part_heading, entries in PART_SPEC:
        if smoke is not None:
            matched = [e for e in entries if e[0] == smoke]
            if not matched:
                continue
            _, filename, label = matched[0]
            groups.append((part_heading, [Source(f"/course/{filename}", filename.removesuffix(".html"), label)]))
            continue
        if volume not in ("full", vol_key):
            continue
        selected = list(entries)
        if volume == "full" and vol_key == "appendix":
            selected.extend(FULL_ONLY_SUPPLEMENTS)
        sources = [
            Source(f"/course/{filename}", filename.removesuffix(".html"), label)
            for _, filename, label in selected
        ]
        groups.append((part_heading, sources))
    return groups


def canonical_course_path(path: str) -> str:
    if path in ("/", "/index.html", "/course", "/course/"):
        return "/course/index.html"
    if path.startswith("/course/") and "." not in path.rsplit("/", 1)[-1]:
        return path + ".html"
    return path


def print_link(href: str, base: str, articles: dict[str, Article]) -> str:
    """Map a resolved site link to an included PDF destination or its published URL."""
    url = urlsplit(href)
    path = url.path
    public = urlsplit(PUBLIC_SITE)
    if (url.scheme, url.netloc) == (public.scheme, public.netloc):
        if path != public.path and not path.startswith(public.path + "/"):
            return href
        path = path.removeprefix(public.path) or "/"
    elif (url.scheme, url.netloc) != ("http", urlsplit(base).netloc):
        return href
    canonical = canonical_course_path(path)
    fragment = unquote(url.fragment)
    target = articles.get(canonical)
    if target is not None and not url.query and (not fragment or fragment in target.ids):
        return "#" + (target.ids[fragment] if fragment else target.source.anchor)
    return PUBLIC_SITE + canonical + (f"?{url.query}" if url.query else "") + (
        f"#{url.fragment}" if url.fragment else ""
    )


def contents(groups: list[tuple[str, list[Article]]], folios: dict[str, int]) -> str:
    blocks = ['<section class="print-front print-contents"><h1>차례</h1>']
    for heading, articles in groups:
        blocks.append(f"<h2>{escape(heading)}</h2><ol class=\"contents\">")
        for article in articles:
            anchor = article.source.anchor
            folio = folios.get(anchor, "0000")
            blocks.append(
                f'<li><a href="#{anchor}">{escape(article.title)}'
                f'<span class="folio">{folio}</span></a></li>'
            )
        blocks.append("</ol>")
    return "".join(blocks) + "</section>"


def destination(reader, anchor: str):
    item = reader.named_destinations.get("/" + anchor)
    if item is None:
        raise ValueError(f"Missing PDF destination {anchor}")
    return item


def page_numbers(reader, groups: list[tuple[str, list[Article]]]) -> dict[str, int]:
    return {
        article.source.anchor: reader.get_destination_page_number(
            destination(reader, article.source.anchor)
        ) + 1
        for _, articles in groups
        for article in articles
    }


def add_outline(writer, reader, groups: list[tuple[str, list[Article]]]) -> None:
    from pypdf.generic import Fit

    def bookmark(title: str, anchor: str, parent=None):
        item = destination(reader, anchor)
        return writer.add_outline_item(
            title=title,
            page_number=reader.get_destination_page_number(item),
            parent=parent,
            fit=Fit.xyz(left=item.left, top=item.top, zoom=0),
        )

    for part_title, articles in groups:
        part = bookmark(part_title, articles[0].source.anchor)
        for article in articles:
            chapter = bookmark(article.title, article.source.anchor, part)
            for sec_title, sec_anchor in article.sections:
                bookmark(sec_title, sec_anchor, chapter)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@contextmanager
def serve(site: Path):
    handler = partial(QuietHandler, directory=str(site))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()


def load_article(page, base: str, source: Source, cover: bool = False) -> Article:
    response = page.goto(base + source.path, wait_until="load")
    if response is None or not response.ok:
        raise ValueError(f"Missing rendered site page: {response.url if response else source.path}")
    result = page.evaluate(EXTRACT, {
        "key": source.key,
        "label": source.label,
        "cover": cover,
    })
    return Article(source, **result)


def pdf_reader(page):
    from pypdf import PdfReader

    return PdfReader(BytesIO(page.pdf(prefer_css_page_size=True, print_background=True, tagged=False)))


def render_volume(
    page,
    base: str,
    groups: list[tuple[str, list[Article]]],
    cover: Article | None,
    title: str,
    path: Path,
) -> int:
    from pypdf import PdfWriter

    chapters = [article for _, group in groups for article in group]
    articles = [cover, *chapters] if cover else chapters
    by_path = {article.source.path: article for article in articles}
    styles = dict.fromkeys(url for article in articles for url in article.styles)
    head = "".join(f'<link rel="stylesheet" href="{escape(url)}">' for url in styles)
    head += f"<style>{CSS}</style>"
    front = cover.markup if cover else ""
    body = front + contents(groups, {}) + "".join(article.markup for article in chapters)
    page.set_content(
        f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>{head}</head><body>{body}</body></html>",
        wait_until="load",
    )
    page.evaluate(
        """
        (links) => {
          const articles = document.querySelectorAll('body > .print-chapter, body > .print-front:not(.print-contents)');
          articles.forEach((article, index) => {
            const anchors = Array.from(article.querySelectorAll('a[href]'))
              .filter(a => !a.classList.contains('print-section-destination'));
            anchors.forEach((link, i) => link.setAttribute('href', links[index][i]));
          });
        }
        """,
        [[print_link(href, base, by_path) for href in article.links] for article in articles],
    )
    page.evaluate(FIT)

    # Pass 1: measure real cover, contents, and chapter page numbers
    draft = pdf_reader(page)
    folios = page_numbers(draft, groups)
    # Pass 2: inject measured page numbers into fixed-width folio cells
    page.locator(".print-contents .folio").evaluate_all(
        "(items, folios) => items.forEach((item, i) => item.textContent = folios[i])",
        list(folios.values()),
    )
    reader = pdf_reader(page)
    if page_numbers(reader, groups) != folios or len(reader.pages) != len(draft.pages):
        raise ValueError("Final contents numbers changed the measured pagination")
    writer = PdfWriter(clone_from=reader)
    writer.add_metadata({"/Title": title})
    add_outline(writer, reader, groups)
    writer.write(path)
    print(f"{path.name}: {len(reader.pages)} pages; {next(iter(folios.values())) - 1} front pages", flush=True)
    return len(reader.pages)


def volume_filename(volume: str, smoke: int | None = None) -> str:
    if smoke is not None:
        return f"vliw-chapter-{smoke:02d}-ko.pdf"
    stem = "book" if volume == "full" else volume
    return f"vliw-{stem}-ko.pdf"


def generate(site: Path, output: Path, chrome: str | None, volumes: tuple[str, ...], smoke: int | None) -> None:
    from playwright.sync_api import sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output, prefix=".print-") as temp, serve(site) as base, sync_playwright() as api:
        staging = Path(temp)
        browser = api.chromium.launch(executable_path=chrome, args=["--disable-dev-shm-usage"])
        page = browser.new_page(
            viewport={"width": 800, "height": 1100},
            color_scheme="light",
            service_workers="block",
        )
        page.route("**/*", lambda route: route.continue_()
                   if route.request.url.startswith(base + "/") else route.abort())
        page.emulate_media(media="print")

        files = {}
        loaded: dict[Source, Article] = {}
        cover = None
        if "full" in volumes and smoke is None:
            cover = load_article(page, base, Source("/course/index.html", "home"), cover=True)
        for volume in volumes:
            groups = []
            for heading, sources in publication_groups(volume, smoke):
                chapters = []
                for source in sources:
                    if source not in loaded:
                        loaded[source] = load_article(page, base, source)
                    chapters.append(loaded[source])
                groups.append((heading, chapters))
            pdf_path = staging / volume_filename(volume, smoke)
            pages = render_volume(page, base, groups, cover if volume == "full" else None, BOOK_TITLE, pdf_path)
            files[pdf_path.name] = {
                "pages": pages,
                "bytes": pdf_path.stat().st_size,
                "sha256": sha256(pdf_path.read_bytes()).hexdigest(),
            }
        if smoke is None:
            source_commit = json.loads((site / "release.json").read_text(encoding="utf-8"))["source_commit"]
            manifest = {"source_commit": source_commit, "files": files}
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        for item_path in sorted(staging.iterdir(), key=lambda item: item.name == "manifest.json"):
            item_path.replace(output / item_path.name)
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, default=ROOT / "build" / "pages", nargs="?")
    parser.add_argument("--output", type=Path, help="Output directory (default: SITE/print)")
    parser.add_argument("--chrome", default=os.environ.get("CHROME_BIN"),
                        help="Chromium executable (default: Playwright's installed browser)")
    parser.add_argument("--part", choices=(*VOLUMES, "all"), default="full")
    parser.add_argument("--smoke-chapter", type=int, choices=range(1, 16), metavar="N")
    args = parser.parse_args()
    volumes = VOLUMES if args.part == "all" else (args.part,)
    if args.smoke_chapter is not None:
        volumes = ("full",)
    site_dir = args.site.resolve()
    out_dir = (args.output or site_dir / "print").resolve()
    generate(site_dir, out_dir, args.chrome, volumes, args.smoke_chapter)


if __name__ == "__main__":
    main()
