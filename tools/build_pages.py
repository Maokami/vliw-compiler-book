"""Build the public GitHub Pages edition from the tracked course files."""

from collections import Counter
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from pages.polish import ENABLE_LEAN, polish_page
from prepare_content import ROOT, public_asset
from refgraph import Page


BLOCK_TAGS = {"p", "li", "pre", "figcaption", "td"}
BLOCK_CLASSES = {"def", "prop", "example", "algo", "math", "practice"}
EXCLUDED_TAGS = {"svg", "nav", "script", "style"}
EXCLUDED_CLASSES = {"widget", "bibliography", "pager"}
WIDGET_CLASSES = {"widget"}
STUDY_CLASSES = {"reader-tools", "study"}
MATH_BLOCK_MAP = {
    "def": ("math-block", "math-block--definition"),
    "prop": ("math-block", "math-block--theorem"),
    "example": ("math-block", "math-block--example"),
}
ENDMATTER_KINDS = {
    "notes": ("notes", False),
    "references": ("references", False),
    "exercises": ("exercises", True),
    "solutions": ("solutions", False),
}
ENDMATTER_HEADING = re.compile(
    r'<h2\b[^>]*\bid="(notes|references|exercises|solutions)"[^>]*>.*?</h2>',
    re.S,
)
ENDMATTER_BOUNDARY = re.compile(
    r'<h2\b|<span\b[^>]*\bid="next"|<details\b[^>]*\bclass="[^"]*\bformal-notes\b'
    r'|<aside\b[^>]*\bclass="[^"]*\b(?:reader-tools|study)\b|</article>',
    re.S,
)
MENU_BUTTON = re.compile(
    r'\s*<button\b[^>]*\bclass="menu-btn"[^>]*>.*?</button>',
    re.S,
)
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")
GENERATED_ID = re.compile(r"passage-[A-Za-z0-9_-]+--[a-f0-9]{16}")
READER_REPO = "Maokami/vliw-compiler-book"
SITE = "https://maokami.github.io/vliw-compiler-book"
READER_CHAPTER = re.compile(r"(?:ch\d\d-[a-z0-9-]+|ap[A-Z]-[a-z0-9-]+)\.html")


def intake_attributes(settings):
    endpoint = settings.get("READER_INTAKE_ENDPOINT", "")
    sitekey = settings.get("READER_INTAKE_SITEKEY", "")
    if not endpoint or not sitekey:
        return ""
    if not re.fullmatch(r"https://vliw-reader-intake\.[a-z0-9-]+\.workers\.dev/submit", endpoint):
        raise ValueError("Expected the VLIW reader intake endpoint")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", sitekey):
        raise ValueError("Invalid public reader intake site key")
    return f' data-intake-endpoint="{endpoint}" data-intake-sitekey="{sitekey}"'


def reader_location(name, source, revision):
    page = Page(name, source)
    anchors = {
        anchor
        for element in page.elements if "data-passage" in element.attrs
        for anchor in (element.attrs.get("id", ""), element.attrs["data-passage"])
        if SAFE_ID.fullmatch(anchor)
    }
    return {"revision": revision, "anchors": sorted(anchors)}


def tracked(*paths):
    output = subprocess.check_output(["git", "ls-files", "-z", "--", *paths], cwd=ROOT)
    return [ROOT / name for name in output.decode().split("\0") if name]


def add_passages(name, source):
    page = Page(name, source)
    existing = Counter(e.attrs["id"] for e in page.elements if e.attrs.get("id"))
    changes, passages, aliases = [], [], []
    section = ""
    in_article, excluded = [], []
    for element in page.elements:
        attrs = element.attrs
        parent = element.parent
        classes = set(page.classes(element))
        in_article.append(element.tag == "article" or (parent >= 0 and in_article[parent]))
        excluded.append(
            element.tag in EXCLUDED_TAGS or bool(classes & EXCLUDED_CLASSES)
            or "data-widget" in attrs or "data-reservation-demo" in attrs
            or (parent >= 0 and excluded[parent])
        )
        if not in_article[-1] or excluded[-1]:
            continue
        start, end = element.flat
        offset = element.raw[0] + 1 + len(element.tag)
        anchor = attrs.get("id", "")
        if element.tag == "h1" and not anchor:
            anchor = "chapter-start"
            if existing[anchor]:
                raise ValueError(f"{name}: duplicate {anchor}")
            existing[anchor] = 1
            changes.append((offset, f' id="{anchor}"'))
        if element.tag in {"h1", "h2", "h3"} and SAFE_ID.fullmatch(anchor):
            section = anchor
        if element.tag not in BLOCK_TAGS and not classes & BLOCK_CLASSES and not anchor:
            continue
        content = " ".join(page.body.text[start:end].split())
        if not content or not section:
            continue
        if "data-former-passage" in attrs:
            former = attrs["data-former-passage"]
            if not GENERATED_ID.fullmatch(former) or not SAFE_ID.fullmatch(anchor) or existing[anchor] != 1:
                raise ValueError(f"{name}: invalid former passage for {anchor!r}")
            aliases.append(former)
        if not anchor:
            digest = hashlib.sha256(content.encode()).hexdigest()[:16]
            anchor = f"passage-{section}--{digest}"
        passages.append((offset, section, anchor, bool(attrs.get("id")) or element.tag == "h1"))

    generated = Counter(anchor for _, _, anchor, explicit in passages if not explicit)
    if len(set(aliases)) != len(aliases) or any(existing[id_] or generated[id_] for id_ in aliases):
        raise ValueError(f"{name}: former passage IDs must be unique")
    for offset, section, anchor, explicit in passages:
        if explicit:
            if existing[anchor] != 1:
                continue
            identity = ""
        elif generated[anchor] == 1 and not existing[anchor]:
            identity = f' id="{anchor}"'
        else:
            # Readers can cite repeated text with its section URL.
            identity = ""
        changes.append((offset, identity + f' data-passage="{section}"'))
    for offset, insert in sorted(changes, key=lambda change: change[0], reverse=True):
        source = source[:offset] + insert + source[offset:]
    return source


def _tag_edits(element, extra_classes):
    """Return non-overlapping (start, end, text) edits to augment an opening tag's classes."""
    if not extra_classes:
        return []
    if "class" in element.attr_spans:
        c_start, c_end = element.attr_spans["class"]
        existing = element.attrs["class"].split()
        additions = [c for c in extra_classes if c not in existing]
        if not additions:
            return []
        return [(c_start, c_end, " ".join(existing + additions))]
    offset = element.raw[0] + 1 + len(element.tag)
    return [(offset, offset, f' class="{" ".join(extra_classes)}"')]


def adapt_vliw_html(name, source, is_chapter=False):
    """Map VLIW body tables, math boxes, and collapsible notes to textbook-ui classes."""
    page = Page(name, source)
    in_article, in_widget, in_study, in_exercises = [], [], [], []
    edits = []
    for element in page.elements:
        attrs = element.attrs
        parent = element.parent
        classes = set(page.classes(element))
        in_article.append(element.tag == "article" or (parent >= 0 and in_article[parent]))
        in_widget.append(
            bool(classes & WIDGET_CLASSES)
            or "data-widget" in attrs
            or "data-reservation-demo" in attrs
            or (parent >= 0 and in_widget[parent])
        )
        in_study.append(bool(classes & STUDY_CLASSES) or (parent >= 0 and in_study[parent]))
        in_exercises.append(
            (element.tag == "ol" and bool(classes & {"chapter-exercises", "exercises"}))
            or (parent >= 0 and in_exercises[parent])
        )
        if not in_article[-1] or in_widget[-1] or in_study[-1]:
            continue
        add_classes = []
        extra_attrs = ""
        if element.tag == "table":
            add_classes.append("tabular")
        elif is_chapter and element.tag == "div" and "callout" not in classes:
            for key, mapped in MATH_BLOCK_MAP.items():
                if key in classes:
                    add_classes.extend(mapped)
                    break
        elif is_chapter and element.tag == "details":
            if "formal-notes" in classes:
                add_classes.append("chapter-appendix")
                if "data-kind" not in attrs:
                    extra_attrs = ' data-kind="formal"'
            elif in_exercises[-1] or (classes & {"impl", "aside"}):
                add_classes.append("reading-detail")
        if add_classes or extra_attrs:
            if extra_attrs:
                close_pos = element.raw[1] - (2 if source[element.raw[1] - 2 : element.raw[1]] == "/>" else 1)
                tag_edits = _tag_edits(element, add_classes)
                tag_edits.append((close_pos, close_pos, extra_attrs))
                edits.extend(tag_edits)
            else:
                edits.extend(_tag_edits(element, add_classes))
    for start, end, replacement in sorted(edits, key=lambda item: (item[0], item[1]), reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def wrap_chapter_endmatter(source):
    """Wrap chapter endmatter (notes, references, exercises, solutions) in Tier 3 drawers."""
    article_open = re.search(r"<article\b[^>]*>", source)
    article_close = source.find("</article>")
    if not article_open or article_close < 0:
        return source
    body = source[article_open.end() : article_close]
    spans = []
    for match in ENDMATTER_HEADING.finditer(body):
        prefix = body[max(0, match.start() - 20) : match.start()]
        if "<summary>" in prefix:
            continue
        kind_key = match.group(1)
        kind, is_open = ENDMATTER_KINDS[kind_key]
        boundary = ENDMATTER_BOUNDARY.search(body, match.end())
        sec_end = boundary.start() if boundary else len(body)
        # Preserve trailing whitespace outside the closing </details>.
        trimmed_end = sec_end
        while trimmed_end > match.end() and body[trimmed_end - 1] in " \t\r\n":
            trimmed_end -= 1
        spans.append((match.start(), match.end(), trimmed_end, kind, is_open))
    for h_start, h_end, sec_end, kind, is_open in reversed(spans):
        open_attr = " open" if is_open else ""
        wrapped = (
            f'<details class="chapter-appendix" data-kind="{kind}"{open_attr}>'
            f"<summary>{body[h_start:h_end]}</summary>"
            f"{body[h_end:sec_end]}"
            "</details>"
        )
        body = body[:h_start] + wrapped + body[sec_end:]
    return source[: article_open.end()] + body + source[article_close:]


def inject_site_header(source):
    """Place a single-row academic header above the book layout."""
    if "<header" in source or '<div class="layout">' not in source:
        return source
    btn_match = MENU_BUTTON.search(source)
    if not btn_match:
        return source
    btn_html = btn_match.group(0).strip()
    source = source[: btn_match.start()] + source[btn_match.end() :]
    header = (
        '<header class="book-header">'
        f"{btn_html}"
        '<div class="header-title-wrapper">'
        '<a class="book-header-title" href="index.html">VLIW 컴파일러 교재</a>'
        "</div>"
        '<a class="book-header-guide" href="reader-guide.html">이용 안내</a>'
        "</header>\n"
    )
    return source.replace('<div class="layout">', header + '<div class="layout">', 1)


def render(name, source, revision, intake=""):
    if re.search(r"carmen|hyperaccel|bertha|confluence|atlassian|/Users/", source, re.I):
        raise ValueError(f"Non-public material in {name}")
    edition = f'<meta name="book-source-commit" content="{revision}">'
    source = source.replace("</head>", edition + f'<link rel="canonical" href="{SITE}/course/{name}"></head>', 1)
    source = inject_site_header(source)
    if name == "index.html":
        source = source.replace(
            "</h1>", '</h1><p><a href="ch01-ilp.html">1장부터 읽기</a> · '
            '<a href="#how">목적별 읽기 순서</a> · <a href="reader-guide.html">교재 이용 안내</a></p>', 1,
        )
        source = adapt_vliw_html(name, source, is_chapter=False)
        source = polish_page(source, is_chapter=False, enable_lean=ENABLE_LEAN)
        assets = '<link rel="stylesheet" href="assets/textbook-ui.css"><link rel="stylesheet" href="assets/reader.css">'
        return source.replace("</head>", assets + "</head>", 1)
    if not READER_CHAPTER.fullmatch(name):
        source = adapt_vliw_html(name, source, is_chapter=False)
        source = polish_page(source, is_chapter=False, enable_lean=ENABLE_LEAN)
        assets = '<link rel="stylesheet" href="assets/textbook-ui.css"><link rel="stylesheet" href="assets/reader.css">'
        return source.replace("</head>", assets + "</head>", 1)
    source = add_passages(name, source)
    repo = "https://github.com/" + READER_REPO
    chapter = name.removesuffix(".html")
    tag = f"[{chapter}]"
    discussions = repo + "/discussions?" + urlencode({"discussions_q": f'"{tag}"'})
    questions = repo + "/issues?" + urlencode({"q": f'is:issue "{tag}" in:title label:"textbook feedback" label:question'})
    issues = repo + "/issues?" + urlencode({"q": f'is:issue "{tag}" in:title -label:question'})
    jumps = [
        (anchor, label) for anchor, label in (("exercises", "연습문제"), ("solutions", "풀이"))
        if f'id="{anchor}"' in source
    ] + [("chapter-discussion", "질문·토론"), ("saved-passages", "저장한 문단")]
    jump_links = "".join(f'<a href="#{anchor}">{label}</a>' for anchor, label in jumps)
    source = source.replace(
        "</h1>", f'</h1><nav class="reader-jumps" aria-label="이 장의 학습 도구">{jump_links}</nav>', 1,
    )
    compose = """
      <div class="reader-compose" hidden>
        <button type="button" data-compose="question">질문하기</button>
        <button type="button" data-compose="correction">수정 제안</button>
      </div>""" if intake else ""
    guide = f"""
    <aside class="reader-tools study" id="reader-tools" aria-label="함께 읽기" data-site="{SITE}" data-repo="{repo}" data-chapter="{chapter}"{intake}>
      <h2>함께 읽기</h2>
      <div class="study-actions">
        {compose}
        <button type="button" id="choose-passage" aria-pressed="false" hidden>문단 고르기</button>
        <a class="reader-guide" href="reader-guide.html">이용 안내</a>
        <small>원고 리비전 <code title="{revision}">{revision[:7]}</code></small>
      </div>
      <p>문장을 선택하거나 문단을 지정해 링크와 인용문을 복사할 수 있습니다.</p>
      <details id="chapter-discussion">
        <summary>이 장의 질문·토론</summary>
        <p><a href="{questions}">GitHub에서 교재 접수 질문 보기</a> ·
          <a href="{discussions}">GitHub Discussions 보기</a></p>
        <button type="button" id="refresh-questions" hidden>새로 고침</button>
        <p id="chapter-questions-status" role="status"></p>
        <ul id="chapter-questions"></ul>
      </details>
      <details id="saved-passages">
        <summary>저장한 문단</summary>
        <p id="saved-passages-status">문단을 선택한 뒤 저장하면 이 브라우저에서 다시 열 수 있습니다.</p>
        <ul id="saved-passage-list"></ul>
      </details>
      <p><a href="{issues}">이 장의 수정 제안과 처리 상태</a></p>
    </aside>
    """
    source = source.replace("</article>", guide + "</article>", 1)
    source = adapt_vliw_html(name, source, is_chapter=True)
    source = wrap_chapter_endmatter(source)
    source = polish_page(source, is_chapter=True, enable_lean=ENABLE_LEAN)
    assets = (
        '<link rel="stylesheet" href="assets/textbook-ui.css">'
        '<link rel="stylesheet" href="assets/reader.css">'
        '<script defer src="assets/reader.js"></script>'
    )
    if intake:
        assets = '<script defer src="assets/intake.js"></script>' + assets
    return source.replace("</head>", assets + "</head>", 1)


def main():
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    intake = intake_attributes(os.environ)
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=build) as temp:
        stage = Path(temp) / "pages"
        for path in tracked("public", "course"):
            relative = path.relative_to(ROOT)
            if relative.parts[0] == "public":
                if relative.as_posix() != "public/index.html":
                    continue
                relative = Path("index.html")
            elif not public_asset(path) or path.name.startswith("_"):
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Expected a regular public file: {relative}")
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if relative.parts[0] == "course" and path.suffix == ".html":
                rendered = render(path.name, path.read_text(), revision, intake)
                target.write_text(rendered)
                if READER_CHAPTER.fullmatch(path.name):
                    location = stage / "course" / "locations" / f"{path.stem}.json"
                    location.parent.mkdir(exist_ok=True)
                    location.write_text(json.dumps(reader_location(path.name, rendered, revision)) + "\n")
            else:
                target.write_bytes(path.read_bytes())
        for asset in ("textbook-ui.css", "reader.css", "reader.js", "intake.js"):
            shutil.copyfile(ROOT / "tools" / "pages" / asset, stage / "course" / "assets" / asset)
        shutil.copyfile(ROOT / "tools" / "pages" / "reader-guide.html", stage / "course" / "reader-guide.html")
        for row in json.loads((ROOT / "docs" / "page-aliases.json").read_text())["aliases"]:
            old, new = row["from"], row["to"]
            if not all(re.fullmatch(r"[\w-]+\.html", name) for name in (old, new)):
                raise ValueError("Invalid chapter redirect")
            target = html.escape(new)
            (stage / "course" / old).write_text(
                f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>옮긴 장</title>'
                f'<a href="{target}">옮긴 장 열기</a><script>location.replace("{target}"+location.search+location.hash)</script>'
            )
        (stage / ".nojekyll").touch()
        (stage / "release.json").write_text(json.dumps({"source_commit": revision}) + "\n")
        destination = build / "pages"
        if destination.exists():
            shutil.rmtree(destination)
        stage.rename(destination)
    print(f"Pages: {revision[:7]} · {destination.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
