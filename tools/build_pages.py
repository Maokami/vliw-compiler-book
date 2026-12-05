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

from prepare_content import ROOT, public_asset
from refgraph import Page


BLOCK_TAGS = {"p", "li", "pre", "figcaption", "td"}
BLOCK_CLASSES = {"def", "prop", "example", "algo", "math", "practice"}
EXCLUDED_TAGS = {"svg", "nav", "script", "style"}
EXCLUDED_CLASSES = {"widget", "bibliography", "pager"}
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")
GENERATED_ID = re.compile(r"passage-[A-Za-z0-9_-]+--[a-f0-9]{16}")
READER_REPO = "Maokami/vliw-compiler-book-public"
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


def render(name, source, revision, intake=""):
    if re.search(r"carmen|hyperaccel|bertha|confluence|atlassian|/Users/", source, re.I):
        raise ValueError(f"Non-public material in {name}")
    edition = f'<meta name="book-source-commit" content="{revision}">'
    source = source.replace("</head>", edition + "</head>", 1)
    if name == "index.html":
        return source.replace(
            "</h1>", '</h1><p><a href="ch01-ilp.html">1장부터 읽기</a> · '
            '<a href="#how">목적별 읽기 순서</a> · <a href="reader-guide.html">교재 이용 안내</a></p>', 1,
        )
    if not READER_CHAPTER.fullmatch(name):
        return source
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
    <section class="reader-tools" id="reader-tools" aria-label="함께 읽기" data-repo="{repo}" data-chapter="{chapter}"{intake}>
      <h2>함께 읽기</h2>
      {compose}
      <p>문장을 선택하거나 문단을 지정해 링크와 인용문을 복사할 수 있습니다.</p>
      <button type="button" id="choose-passage" aria-pressed="false" hidden>문단 고르기</button>
      <a href="reader-guide.html">이용 안내</a>
      <small>원고 리비전 <code title="{revision}">{revision[:7]}</code></small>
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
    </section>
    """
    source = source.replace("</article>", guide + "</article>", 1)
    assets = '<link rel="stylesheet" href="assets/reader.css"><script defer src="assets/reader.js"></script>'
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
        for asset in ("reader.css", "reader.js", "intake.js"):
            shutil.copyfile(ROOT / "tools" / "pages" / asset, stage / "course" / "assets" / asset)
        shutil.copyfile(ROOT / "tools" / "pages" / "reader-guide.html", stage / "course" / "reader-guide.html")
        shutil.copyfile(ROOT / "tools" / "pages" / "README.md", stage / "README.md")
        templates = stage / ".github" / "ISSUE_TEMPLATE"
        templates.mkdir(parents=True)
        shutil.copyfile(ROOT / "tools" / "pages" / "correction.md", templates / "correction.md")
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
