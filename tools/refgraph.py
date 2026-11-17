#!/usr/bin/env python3
"""Numbered targets of the textbook and the mentions that point at them.

Run from the project root:

  python3 tools/refgraph.py --check          # exit 1 if an internal mention does not resolve
  python3 tools/refgraph.py --stats          # target and mention counts by kind
  python3 tools/refgraph.py --list targets|mentions|external|suspects [--page FILE]
  python3 tools/refgraph.py --json OUT.json  # the whole graph, for other tools

Targets are chapters (h1), sections (<span class="sec">), boxes
(<span class="head">정의 N.i …), table and figure captions. Mentions are the
plain-text references to them ("9장", "8.3절", "정의 2.2, 2.3", "부록 B", "B.1절")
and links into book pages.

A tree is in one numbering at a time: before the renumbering in
docs/renumber-map.json every page uses the old numbers, after it every page uses
the new ones. New chapters (entries without "from") are written only after the
transition commit, so their files must not exist while the old pages do.

Numbers that belong to other books or to the previous edition ("Aho 외의 10.4절",
"이전 판 8장") are external. Context rules catch most of them; the rest are listed
in docs/renumber-exclusions.json as (page, exact text fragment).

Only the current edition is scanned (index, ch*, ap*, glossary, cheatsheet,
references). The previous edition (NN-*.html) keeps its own numbering.
Standard library only.
"""
import argparse
import bisect
import html
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COURSE = os.path.join(ROOT, "course")
MAP_PATH = os.path.join(ROOT, "docs", "renumber-map.json")
EXCLUSIONS_PATH = os.path.join(ROOT, "docs", "renumber-exclusions.json")

BOOK_PAGE = re.compile(r"^(?:ch\d\d-[\w-]+|ap[A-Z]-[\w-]+|index|glossary|cheatsheet|references)\.html$")
CHAPTER_PAGE = re.compile(r"^(?:ch(\d\d)|ap([A-Z]))-([\w-]+)\.html$")

# ---------------------------------------------------------------------------
# Grammar
# ---------------------------------------------------------------------------
KINDS = ["연습 문제", "알고리즘", "정의", "성질", "정리", "예제", "실습", "표", "그림"]
CH = r"(?:\d{1,2}|[A-Z])"                           # chapter part of a dotted label
CHN = r"\d{1,2}"                                    # chapter number in "N장"
SP = "[ \u00a0]"                                    # space or no-break space
SEP = SP + r"*(?:[–\-~·,→]|와|과|및|또는)" + SP + r"*"
NOT_BEFORE = r"(?<![0-9A-Za-z.\-_/])"
LBL = CH + r"\.\d{1,2}(?:\.\d{1,2})*"
SUFFIX = r"(?:\([a-z가-힣]\))?"
BOX_ITEM = LBL + SUFFIX
BOX_NEXT = r"(?:" + SEP + LBL + SUFFIX + r"(?!" + SP + r"?절|\.\d))"
MENTION = re.compile(
    r"(?P<box>(?<![가-힣A-Za-z])(?P<kind>" + "|".join(KINDS) + r")" + SP + r"?"
    + r"(?P<boxlist>" + BOX_ITEM + r"(?!" + SP + r"?절|\.\d)" + BOX_NEXT + r"*))"
    + r"|(?P<sec>" + NOT_BEFORE + r"(?P<seclist>" + LBL + r"(?:" + SEP + LBL + r")*)" + SP + r"?절)"
    + r"|(?P<chap>" + NOT_BEFORE + r"(?P<chaplist>" + CHN + r"(?:" + SEP + CHN + r")*)" + SP + r"?장)"
    + r"|(?P<app>부록" + SP + r"?(?P<applist>[A-Z](?:" + SEP + r"[A-Z])*)(?![A-Za-z]))"
)
LIST_ITEM_CHAP = re.compile(r"(" + CHN + r")")
LIST_ITEM_APP = re.compile(r"([A-Z])")
LIST_ITEM_LBL = re.compile(r"(" + CH + r")\.(\d{1,2}(?:\.\d{1,2})*)(" + SUFFIX + r")")
RANGE_SEP = re.compile(SP + r"*[–\-~]" + SP + r"*$")

LABEL_CHAPTER = re.compile(r"^\s*(?P<whole>(?P<num>" + CHN + r")장|부록" + SP + r"?(?P<app>[A-Z]))")
LABEL_SEC = re.compile(r"^\s*(?P<chap>" + CH + r")\.(?P<local>\d{1,2}(?:\.\d{1,2})*)\s*$")
LABEL_BOX = re.compile(r"^\s*(?P<kind>" + "|".join(KINDS) + r")" + SP + r"?(?P<chap>" + CH + r")\.(?P<local>\d{1,2})(?P<suffix>" + SUFFIX + r")")

# Context rules for numbers that belong to other books or the previous edition.
EXTERNAL_BEFORE = [
    ("previous-edition", re.compile(r"이전" + SP + r"?판(?:의)?" + SP + r"*$")),
    ("book-edition", re.compile(r"\d판(?:의)?" + SP + r"*$")),
    ("et-al", re.compile(r"외(?:의)?" + SP + r"*$")),
    ("same-book", re.compile(r"같은" + SP + r"책(?:의)?" + SP + r"*$")),
    ("author", re.compile(r"(?<![A-Za-z])[A-Z][a-zà-ÿ][A-Za-zà-ÿ]*(?:·[A-Z][a-zà-ÿ][A-Za-zà-ÿ]*)*(?:의)?" + SP + r"*$")),
    ("year", re.compile(r"(?<!\d)(?:19|20)\d\d[a-z]?(?:의|,)?" + SP + r"*$")),
]
LIST_GAP = re.compile(r"^" + SP + r"*(?:[,·]|와|과|및|또는)" + SP + r"*$")

INLINE = {"a", "abbr", "b", "bdi", "cite", "code", "em", "i", "kbd", "mark", "q", "s", "samp",
          "small", "span", "strong", "sub", "sup", "time", "u", "var", "tspan", "wbr"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr", "path", "rect", "line", "circle", "polyline", "polygon", "use", "stop", "ellipse"}
TOKEN = re.compile(r"<!--.*?-->|<(script|style)\b[^>]*>.*?</\1\s*>|<(/?)([A-Za-z][\w:-]*)"
                   r"((?:[^>\"']|\"[^\"]*\"|'[^']*')*?)(/?)>", re.S)
ATTR = re.compile(r"([\w:.-]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+)))?")
ENTITY = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);")
TEXT_ATTRS = {"data-caption"}   # attribute values that readers see as text


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
@dataclass
class Atom:
    """One chapter-part token in the page source that a renumbering rewrites."""
    start: int          # raw offset in the page source
    end: int
    value: str          # "9", "B"; for a link, the href value


@dataclass
class Target:
    page: str
    kind: str           # chapter, section, 정의, 성질, …, 표, 그림
    chap: str           # "9", "B"
    local: str          # "4", "2.1", "" for a chapter
    suffix: str
    anchor: str
    line: int
    atom: Atom
    form: str = ""      # chapter: "장" or "부록"
    span: tuple = (0, 0)  # raw span of the whole label ("부록 B" or "9")
    slug: str = ""
    within: tuple = ()  # ids of the enclosing h2 and h3 sections

    @property
    def label(self):
        return self.chap + ("." + self.local if self.local else "")


@dataclass
class Mention:
    page: str
    line: int
    kind: str           # chapter, section, 정의, …, link
    text: str           # matched text as the reader sees it
    items: list         # [(chap, local, suffix)] expanded from lists; ranges keep endpoints
    atoms: list         # Atom per item, in the same order
    ranges: list        # [(i, j)] index pairs of items joined by a range dash
    form: str = ""      # chapter mentions: "장" | "부록" | "col"; links: "href"
    span: tuple = (0, 0)  # raw span of the whole mention (when contiguous)
    flat: tuple = (0, 0)
    segment: str = "body"
    external: str = ""  # reason when the number is not this book's
    before: str = ""    # text just before, for reports
    after: str = ""
    keys: list = field(default_factory=list)   # resolved target keys
    unresolved: list = field(default_factory=list)
    column: str = ""    # "장" or "절" when the mention sits in a table column of that name


@dataclass
class Segment:
    text: str
    pos: list           # raw offset per character, -1 for synthetic separators
    name: str = "body"


@dataclass
class Element:
    tag: str
    attrs: dict
    attr_spans: dict
    raw: tuple
    flat: tuple
    parent: int


# ---------------------------------------------------------------------------
# Page parsing
# ---------------------------------------------------------------------------
def _decode(raw, a, b, out, pos):
    i = a
    while i < b:
        if raw[i] == "&":
            m = ENTITY.match(raw, i, b)
            if m:
                for ch in html.unescape(m.group(0)):
                    out.append(ch)
                    pos.append(i)
                i = m.end()
                continue
        out.append(raw[i])
        pos.append(i)
        i += 1


def _attrs(body, base):
    attrs, spans = {}, {}
    for m in ATTR.finditer(body):
        name = m.group(1).lower()
        for g in (2, 3, 4):
            if m.group(g) is not None:
                attrs[name] = m.group(g)
                spans[name] = (base + m.start(g), base + m.end(g))
                break
        else:
            attrs[name] = ""
            spans[name] = (base + m.end(1), base + m.end(1))
        spans.setdefault("_" + name, (base + m.start(), base + m.end()))
    return attrs, spans


class Page:
    """A page split into reader-visible text (with raw offsets) and an element list."""

    def __init__(self, name, src):
        self.name, self.src = name, src
        self.lines = [m.start() for m in re.finditer(r"\n", src)]
        text, pos = [], []
        self.elements = []
        self.segments = []
        stack = []
        last = 0
        for m in TOKEN.finditer(src):
            _decode(src, last, m.start(), text, pos)
            last = m.end()
            if m.group(0).startswith("<!--") or m.group(1):
                continue
            closing, tag, body = m.group(2) == "/", m.group(3).lower(), m.group(4)
            selfclose = m.group(5) == "/"
            if tag not in INLINE:
                text.append("\n")
                pos.append(-1)
            if closing:
                for k in range(len(stack) - 1, -1, -1):
                    if self.elements[stack[k]].tag == tag:
                        for idx in stack[k:]:
                            e = self.elements[idx]
                            e.flat = (e.flat[0], len(text))
                        del stack[k:]
                        break
                continue
            attrs, spans = _attrs(body, m.start(4))
            el = Element(tag, attrs, spans, (m.start(), m.end()), (len(text), len(text)),
                         stack[-1] if stack else -1)
            self.elements.append(el)
            idx = len(self.elements) - 1
            for name in TEXT_ATTRS & set(attrs):
                a, b = spans[name]
                seg_text, seg_pos = [], []
                _decode(src, a, b, seg_text, seg_pos)
                self.segments.append(Segment("".join(seg_text), seg_pos, f"{tag}[{name}]"))
            if tag not in VOID and not selfclose:
                stack.append(idx)
        _decode(src, last, len(src), text, pos)
        self.segments.insert(0, Segment("".join(text), pos, "body"))
        self.body = self.segments[0]

    def line(self, raw):
        return bisect.bisect_right(self.lines, raw - 1) + 1 if raw >= 0 else 0

    def classes(self, el):
        return el.attrs.get("class", "").split()

    def anchor(self, idx):
        """Nearest id on the element or an ancestor."""
        while idx >= 0:
            el = self.elements[idx]
            if el.attrs.get("id"):
                return el.attrs["id"]
            idx = el.parent
        return ""

    def raw_span(self, seg, a, b):
        """Raw span of seg.text[a:b] when it is contiguous in the source, else None."""
        pos = seg.pos[a:b]
        if not pos or -1 in pos:
            return None
        start, end = pos[0], pos[-1]
        m = ENTITY.match(self.src, end) if self.src[end] == "&" else None
        end = m.end() if m else end + 1
        raw = self.src[start:end]
        if "<" in raw or html.unescape(raw) != seg.text[a:b]:
            return None
        return (start, end)

    def inside(self, idx, cls):
        """Whether the element or an ancestor has this class."""
        while idx >= 0:
            if cls in self.classes(self.elements[idx]):
                return True
            idx = self.elements[idx].parent
        return False


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
def page_slug(name):
    m = CHAPTER_PAGE.match(name)
    return m.group(3) if m else name[:-5]


def _atom(page, seg, a, b, value):
    span = page.raw_span(seg, a, b)
    if span is None:
        raise ValueError(f"{page.name}:{page.line(seg.pos[a])}: label {value!r} is split by markup")
    return Atom(span[0], span[1], value)


def find_targets(page):
    seg = page.body
    out = []
    h2 = h3 = ""
    for idx, el in enumerate(page.elements):
        if el.tag in ("h1", "h2"):
            h2, h3 = el.attrs.get("id", ""), ""
        elif el.tag == "h3":
            h3 = el.attrs.get("id", "")
        a, b = el.flat
        text = seg.text[a:b]
        cls = page.classes(el)
        if el.tag == "h1":
            m = LABEL_CHAPTER.match(text)
            if not m:
                continue
            g = "num" if m.group("num") else "app"
            value = m.group(g)
            atom = _atom(page, seg, a + m.start(g), a + m.end(g), value)
            span = page.raw_span(seg, a + m.start("whole"), a + m.end("whole"))
            t = Target(page.name, "chapter", value, "", "", page.anchor(idx), page.line(atom.start), atom,
                       form="부록" if g == "app" else "장", span=span or (atom.start, atom.end))
        elif el.tag == "span" and "sec" in cls:
            m = LABEL_SEC.match(text)
            if not m:
                continue
            atom = _atom(page, seg, a + m.start("chap"), a + m.end("chap"), m.group("chap"))
            t = Target(page.name, "section", m.group("chap"), m.group("local"), "",
                       page.anchor(el.parent), page.line(atom.start), atom, span=(atom.start, atom.end))
        elif (el.tag == "span" and "head" in cls) or el.tag in ("caption", "figcaption"):
            if page.inside(idx, "formal-notes"):
                continue  # the proof notes name boxes of the chapter; they are mentions
            m = LABEL_BOX.match(text)
            if not m:
                continue
            kind = m.group("kind")
            if el.tag == "caption" and kind != "표" or el.tag == "figcaption" and kind != "그림":
                continue
            atom = _atom(page, seg, a + m.start("chap"), a + m.end("chap"), m.group("chap"))
            t = Target(page.name, kind, m.group("chap"), m.group("local"), m.group("suffix"),
                       page.anchor(idx), page.line(atom.start), atom, span=(atom.start, atom.end))
        else:
            continue
        t.slug = page_slug(page.name)
        t.within = tuple(x for x in (h2, h3) if x)
        out.append(t)
    return out


# ---------------------------------------------------------------------------
# Mentions
# ---------------------------------------------------------------------------
def _items(page, seg, m, group, pattern, kind):
    a = m.start(group)
    body = m.group(group)
    items, atoms, ranges = [], [], []
    prev_end = None
    for im in pattern.finditer(body):
        if kind == "chapter":
            chap, local, suffix = im.group(1), "", ""
        else:
            chap, local, suffix = im.group(1), im.group(2), im.group(3)
        if prev_end is not None and RANGE_SEP.search(body[prev_end:im.start()]):
            ranges.append((len(items) - 1, len(items)))
        items.append((chap, local, suffix))
        atoms.append(_atom(page, seg, a + im.start(1), a + im.end(1), chap))
        prev_end = im.end()
    return items, atoms, ranges


def chapter_parts(m):
    """Chapter parts named by a MENTION match: "정의 9.1, 10.2" gives ["9", "10"], "부록 A·B" ["A", "B"]."""
    if m.group("box"):
        return [x.group(1) for x in LIST_ITEM_LBL.finditer(m.group("boxlist"))]
    if m.group("sec"):
        return [x.group(1) for x in LIST_ITEM_LBL.finditer(m.group("seclist"))]
    if m.group("chap"):
        return LIST_ITEM_CHAP.findall(m.group("chaplist"))
    return LIST_ITEM_APP.findall(m.group("applist"))


def find_mentions(page, labels):
    """labels: set of raw offsets of target label atoms (skipped as mentions)."""
    out = []
    for seg in page.segments:
        for m in MENTION.finditer(seg.text):
            if m.group("box"):
                kind = m.group("kind")
                items, atoms, ranges = _items(page, seg, m, "boxlist", LIST_ITEM_LBL, kind)
                form = ""
            elif m.group("sec"):
                kind = "section"
                items, atoms, ranges = _items(page, seg, m, "seclist", LIST_ITEM_LBL, kind)
                form = ""
            elif m.group("chap"):
                kind = "chapter"
                items, atoms, ranges = _items(page, seg, m, "chaplist", LIST_ITEM_CHAP, kind)
                form = "장"
            else:
                kind = "chapter"
                items, atoms, ranges = _items(page, seg, m, "applist", LIST_ITEM_APP, kind)
                form = "부록"
            if atoms and atoms[0].start in labels:
                continue
            span = page.raw_span(seg, m.start(), m.end())
            raw0 = seg.pos[m.start()]
            line_start = seg.text.rfind("\n", 0, m.start()) + 1
            line_end = seg.text.find("\n", m.end())
            line_end = len(seg.text) if line_end < 0 else line_end
            out.append(Mention(page.name, page.line(raw0), kind, m.group(0), items, atoms, ranges, form,
                               span or (-1, -1), (m.start(), m.end()), seg.name,
                               before=seg.text[max(line_start, m.start() - 60):m.start()],
                               after=seg.text[m.end():min(line_end, m.end() + 30)]))
    return out


COLUMN_ATOM = {
    "장": re.compile(r"(?<![0-9A-Za-z.])(\d{1,2})(?![0-9.]|" + SP + r"?[장절])"),
    "절": re.compile(r"(?<![0-9A-Za-z.])((?:\d{1,2}|[A-Z])\.\d{1,2}(?:\.\d{1,2})*)(?![0-9.]|" + SP + r"?절)"),
}


def find_column_mentions(page, mentions):
    """Bare numbers in a table column headed "장" or "절" ("7, 10", "8.8") are mentions too."""
    seg = page.body
    children = {}
    for idx, el in enumerate(page.elements):
        children.setdefault(el.parent, []).append(idx)

    def rows(idx):
        for c in children.get(idx, []):
            if page.elements[c].tag == "tr":
                yield c
            elif page.elements[c].tag in ("thead", "tbody", "tfoot"):
                yield from rows(c)

    def cells(tr):
        col = 0
        for c in children.get(tr, []):
            el = page.elements[c]
            if el.tag in ("td", "th"):
                yield col, c
                col += int(el.attrs.get("colspan", "1") or 1)

    out = []
    for idx, el in enumerate(page.elements):
        if el.tag != "table":
            continue
        trs = list(rows(idx))
        if not trs:
            continue
        head = {col: seg.text[slice(*page.elements[c].flat)].strip() for col, c in cells(trs[0])
                if page.elements[c].tag == "th"}
        columns = {col: name for col, name in head.items() if name in COLUMN_ATOM}
        for tr in trs[1:]:
            for col, c in cells(tr):
                if col not in columns:
                    continue
                a, b = page.elements[c].flat
                inside = [m for m in mentions if m.segment == "body" and a <= m.flat[0] and m.flat[1] <= b]
                for m in inside:
                    m.column = columns[col]
                for am in COLUMN_ATOM[columns[col]].finditer(seg.text, a, b):
                    if any(m.flat[0] <= am.start() < m.flat[1] for m in inside):
                        continue
                    label = am.group(1)
                    if columns[col] == "장":
                        kind, items = "chapter", [(label, "", "")]
                    else:
                        chap, local = label.split(".", 1)
                        kind, items = "section", [(chap, local, "")]
                    atom = _atom(page, seg, am.start(1), am.start(1) + len(items[0][0]), items[0][0])
                    out.append(Mention(page.name, page.line(atom.start), kind, label, items, [atom], [], "col",
                                       page.raw_span(seg, am.start(1), am.end(1)) or (-1, -1),
                                       (am.start(1), am.end(1)), "body", before=seg.text[a:am.start(1)].strip(),
                                       after=seg.text[am.end(1):b].strip(), column=columns[col]))
    return out


def find_links(page):
    """Links into book pages."""
    out = []
    for el in page.elements:
        if el.tag != "a" or "href" not in el.attrs:
            continue
        value = html.unescape(el.attrs["href"])
        target, _, frag = value.partition("#")
        if re.match(r"^[a-z]+:", target) or (target and not BOOK_PAGE.match(target)):
            continue
        target = target or page.name
        a, b = el.attr_spans["href"]
        text = page.body.text[el.flat[0]:el.flat[1]].strip()
        out.append(Mention(page.name, page.line(el.raw[0]), "link", text, [(target, frag, "")],
                           [Atom(a, b, value)], [], "href", el.attr_spans["_href"], el.flat))
    return out


# ---------------------------------------------------------------------------
# Exclusions and external numbers
# ---------------------------------------------------------------------------
def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_exclusions(path=EXCLUSIONS_PATH):
    if not os.path.exists(path):
        return []
    data = json.loads(read_text(path))
    return data.get("exclusions", [])


def classify_external(page, mentions, exclusions):
    """Mark mentions whose numbers belong to another book.

    Returns {index: problem} for the exclusion entries of this page that cover no mention or that
    occur in more than one place. A fragment marks every place it occurs, so a short fragment that
    also matches a sentence written later would mark that sentence's number external without a word."""
    used, found = set(), {}
    body = page.body.text
    spans = []
    for i, ex in enumerate(exclusions):
        if ex["page"] != page.name:
            continue
        start = 0
        while True:
            k = body.find(ex["text"], start)
            if k < 0:
                break
            spans.append((k, k + len(ex["text"]), i))
            found[i] = found.get(i, 0) + 1
            start = k + 1
    prev = None
    for mt in mentions:
        if mt.kind == "link":
            continue
        if mt.segment == "body":
            for a, b, i in spans:
                if a <= mt.flat[0] and mt.flat[1] <= b:
                    mt.external = "exclusion"
                    used.add(i)
                    break
        if not mt.external:
            for reason, rule in EXTERNAL_BEFORE:
                if rule.search(mt.before):
                    mt.external = reason
                    break
        if (not mt.external and prev is not None and prev.external and prev.segment == mt.segment
                and LIST_GAP.match(body[prev.flat[1]:mt.flat[0]] if mt.segment == "body" else "")):
            mt.external = "list:" + prev.external
        prev = mt
    problems = {i: "matches no mention (" + ("covers no number" if i in found else "is not in the page text") + ")"
                for i, ex in enumerate(exclusions) if ex["page"] == page.name and i not in used}
    for i, count in found.items():
        if i not in problems and count > 1:
            problems[i] = f"matches {count} places on the page; lengthen it so it names one place"
    return problems


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------
def load_map(path=MAP_PATH):
    if not os.path.exists(path):
        return None
    return json.loads(read_text(path))


def read_pages(course=COURSE):
    pages = {}
    for name in sorted(os.listdir(course)):
        if BOOK_PAGE.match(name):
            pages[name] = read_text(os.path.join(course, name))
    return pages


class Graph:
    """Targets, mentions and their resolution for a set of book pages."""

    def __init__(self, sources, renumber=None, exclusions=None):
        self.sources = dict(sources)
        self.map = renumber
        self.exclusions = load_exclusions() if exclusions is None else exclusions
        self.pages = {n: Page(n, s) for n, s in sorted(self.sources.items())}
        self.targets, self.mentions, self.errors, self.warnings = [], [], [], []
        for name, page in self.pages.items():
            try:
                targets = find_targets(page)
            except ValueError as e:
                self.errors.append(str(e))
                targets = []
            self.targets += targets
            labels = {t.atom.start for t in targets}
            try:
                mentions = find_mentions(page, labels)
                mentions = sorted(mentions + find_column_mentions(page, mentions),
                                  key=lambda x: (x.segment != "body", x.flat[0]))
            except ValueError as e:
                self.errors.append(str(e))
                mentions = []
            for i, problem in sorted(classify_external(page, mentions, self.exclusions).items()):
                self.errors.append(f"{name}: exclusion {self.exclusions[i]['text']!r} {problem}")
            links = find_links(page)
            merged = sorted(mentions + links, key=lambda x: (x.atoms[0].start if x.atoms else 0))
            self.mentions += merged
        self._namespaces()
        self._index()
        self._resolve()
        self._check_link_text()

    # -- numbering namespaces ------------------------------------------------
    def _namespaces(self):
        """The whole tree is in the old numbering until the renumbering is applied, then in the new one."""
        self.state = "plain"
        self.ns_of = {n: "old" for n in self.pages}
        self.froms = set()
        entries = (self.map or {}).get("chapters", [])
        if not entries:
            return
        self.froms = {e["from"] for e in entries if e.get("from")}
        renamed = {e["from"] for e in entries if e.get("from") and e.get("from") != e.get("to")}
        new_files = {e["to"] for e in entries if not e.get("from")}
        if renamed & set(self.pages):
            self.state = "pre"
            for n in sorted(new_files & set(self.pages)):
                self.errors.append(f"{n}: new chapter file exists before the renumbering; new chapters are "
                                   f"written in the new numbering on top of the transition commit")
        else:
            self.state = "post"
            self.ns_of = {n: "new" for n in self.pages}

    def _index(self):
        self.by_key = {}
        self.page_by_slug = {page_slug(n): n for n in self.pages}
        planned = {}
        for e in (self.map or {}).get("chapters", []):
            planned[e["slug"]] = e
        self.planned = planned
        numbers = {"old": {}, "new": {}}
        for t in self.targets:
            if t.kind == "chapter":
                ns = self.ns_of[t.page]
                if t.chap in numbers[ns] and numbers[ns][t.chap] != t.slug:
                    self.errors.append(f"{t.page}:{t.line}: chapter {t.chap} is also {numbers[ns][t.chap]}")
                numbers[ns][t.chap] = t.slug
        chapters = {t.page for t in self.targets if t.kind == "chapter"}
        for t in self.targets:
            if t.page not in chapters:
                ns = self.ns_of[t.page]
                if numbers[ns].setdefault(t.chap, t.slug) != t.slug:
                    self.errors.append(f"{t.page}:{t.line}: label prefix {t.chap} is also {numbers[ns][t.chap]}")
        for e in planned.values():
            # after the transition, new chapters not written yet keep their place in the new numbering
            if e.get("new") and (e.get("from") in self.pages or e.get("to") not in self.pages):
                numbers["new"].setdefault(e["new"], e["slug"])
        self.numbers = numbers
        for t in self.targets:
            chap = self.chapter_slug(t.chap, t.page)
            if chap is None:
                self.errors.append(f"{t.page}:{t.line}: {t.kind} {t.label} has an unknown chapter part")
                continue
            if chap != t.slug:
                self.errors.append(f"{t.page}:{t.line}: {t.kind} {t.label} is numbered for chapter "
                                   f"{chap!r}, not this page")
            key = (t.slug, t.kind, t.local)
            if key in self.by_key and t.suffix == "" and self.by_key[key].suffix == "":
                self.errors.append(f"{t.page}:{t.line}: duplicate {t.kind} {t.label}")
            self.by_key.setdefault(key, t)
        self.anchors = {n: {e.attrs["id"] for e in p.elements if e.attrs.get("id")} for n, p in self.pages.items()}

    def chapter_slug(self, chap, page):
        """Slug of the chapter that a chapter part means on this page, or None."""
        return self.numbers[self.ns_of.get(page, "old")].get(chap)

    def _resolve(self):
        for mt in self.mentions:
            if mt.external:
                continue
            if mt.kind == "link":
                target, frag, _ = mt.items[0]
                if target not in self.pages:
                    if self.map and target in self.froms and self.state == "post":
                        mt.unresolved.append(f"link to renamed page {target}")
                    continue  # non-book links are check_pages.py's job
                if frag and frag not in self.anchors[target]:
                    mt.unresolved.append(f"missing anchor {target}#{frag}")
                    continue
                mt.keys.append((page_slug(target), "link", frag))
                continue
            for chap, local, _ in mt.items:
                slug = self.chapter_slug(chap, mt.page)
                if slug is None:
                    mt.unresolved.append(f"no chapter {chap}")
                    continue
                if mt.kind == "chapter":
                    if slug not in self.page_by_slug:
                        self.warnings.append(f"{mt.page}:{mt.line}: {mt.text} names planned chapter {slug!r}")
                    mt.keys.append((slug, "chapter", ""))
                    continue
                key = (slug, mt.kind, local)
                if key not in self.by_key:
                    if slug not in self.page_by_slug:
                        self.warnings.append(f"{mt.page}:{mt.line}: {mt.text} names planned chapter {slug!r}")
                        mt.keys.append(key)
                        continue
                    mt.unresolved.append(f"no {mt.kind} {chap}.{local}")
                    continue
                mt.keys.append(key)
            for i, j in mt.ranges:
                self._check_range(mt, i, j)

    def _check_link_text(self):
        """A link whose text is one mention must point at that target or the section holding it."""
        inner = {}
        for m in self.mentions:
            if m.kind != "link" and m.segment == "body" and not m.external:
                inner.setdefault(m.page, []).append(m)
        for link in self.mentions:
            if link.kind != "link" or not link.keys:
                continue
            slug, _, frag = link.keys[0]
            inside = [m for m in inner.get(link.page, [])
                      if link.flat[0] <= m.flat[0] and m.flat[1] <= link.flat[1]]
            if len(inside) != 1 or not inside[0].keys:
                continue
            verdicts = []
            for key in inside[0].keys:
                t = self.by_key.get(key)
                if key[1] == "chapter":
                    verdicts.append(key[0] == slug)
                elif t is not None:
                    verdicts.append(t.slug == slug and (not frag or frag == t.anchor or frag in t.within))
            # a list or range ("정의 9.6–9.8") may link to the section of any one item
            if verdicts and not any(verdicts):
                link.unresolved.append(f"link text {inside[0].text!r} names {inside[0].keys}, "
                                       f"but the link goes to {link.atoms[0].value}")

    def _check_range(self, mt, i, j):
        """Every number inside a range must exist too (8.2–8.4 needs 8.3)."""
        (c1, l1, _), (c2, l2, _) = mt.items[i], mt.items[j]
        if mt.kind == "chapter" or c1 != c2 or ("." in l1 and l1.rsplit(".", 1)[0] != l2.rsplit(".", 1)[0]):
            return
        head = l1.rsplit(".", 1)[0] + "." if "." in l1 else ""
        a, b = int(l1.rsplit(".", 1)[-1]), int(l2.rsplit(".", 1)[-1])
        slug = self.chapter_slug(c1, mt.page)
        if slug not in self.page_by_slug:
            return
        for k in range(a + 1, b):
            if (slug, mt.kind, f"{head}{k}") not in self.by_key:
                mt.unresolved.append(f"range {mt.text} skips missing {mt.kind} {c1}.{head}{k}")

    # -- reports ---------------------------------------------------------------
    def internal(self):
        return [m for m in self.mentions if not m.external]

    def external(self):
        return [m for m in self.mentions if m.external]

    def problems(self):
        out = list(self.errors)
        for m in self.mentions:
            for u in m.unresolved:
                out.append(f"{m.page}:{m.line}: {m.text!r}: {u}")
        return out

    def bare_numbers(self, chapters):
        """Dotted numbers N.k (N in chapters) that no label or mention accounts for."""
        pat = re.compile(NOT_BEFORE + r"(" + "|".join(re.escape(c) for c in sorted(chapters, key=len, reverse=True))
                         + r")\.\d{1,2}(?:\.\d{1,2})*(?!\d)")
        covered, labels = {}, {}
        for m in self.mentions:
            if m.kind != "link" and m.segment == "body":
                covered.setdefault(m.page, []).append(m.flat)
        for t in self.targets:
            labels.setdefault(t.page, set()).add(t.atom.start)
        out = []
        for name, page in self.pages.items():
            text = page.body.text
            for m in pat.finditer(text):
                if any(a <= m.start() < b for a, b in covered.get(name, [])):
                    continue
                if page.body.pos[m.start()] in labels.get(name, set()):
                    continue
                ctx = text[max(0, m.start() - 30):m.end() + 20].replace("\n", " ")
                out.append((name, m.group(0), ctx, page.line(page.body.pos[m.start()])))
        return out

    def suspects(self):
        """Internal mentions that look like citations of another book: worth a human look."""
        cue = re.compile(r"[A-Z][a-z]+|<cite|판|책|논문|보고서|명세|문서")
        return [m for m in self.internal() if m.kind != "link" and cue.search(m.before[-40:])]

    def stats(self):
        from collections import Counter
        targets = Counter(t.kind for t in self.targets)
        internal = Counter(m.kind for m in self.internal())
        external = Counter(m.external.split(":")[-1] for m in self.external())
        return {"targets": dict(targets), "targets_total": sum(targets.values()),
                "internal_mentions": dict(internal), "internal_total": sum(internal.values()),
                "external_mentions": dict(external), "external_total": sum(external.values()),
                "pages": len(self.pages), "state": self.state}


def suspect_key(m):
    """Identity of a suspect that survives edits elsewhere on the page: page, text and the words just before."""
    return {"page": m.page, "text": m.text, "before": " ".join(m.before[-20:].split())}


# How to fix each kind of problem; printed after the failures and used as test messages.
ADVICE = [
    ("matches no mention", "제외 조각: 이 문장은 docs/renumber-exclusions.json의 조각이다. 본문을 고쳤다면 조각을 함께 "
                           "고쳐라. 조각은 태그를 지운 본문 글자와 정확히 같고 번호를 덮어야 한다."),
    ("so it names one place", "제외 조각이 여러 곳: 조각은 쪽 안에서 나오는 모든 곳의 번호를 외부로 만든다. 같은 쪽에 "
                              "새로 쓴 이 책의 번호도 함께 덮일 수 있다. docs/renumber-exclusions.json의 조각을 앞뒤 "
                              "낱말로 늘려 쪽 안에서 한 곳에만 나오게 하라."),
    ("no chapter", "없는 번호: 다른 책·이전 판의 번호라면 'Aho 외의 10.4절', '이전 판 8장'처럼 저자·판을 바로 앞에 쓰거나 "
                   "docs/renumber-exclusions.json에 (페이지, 조각)을 더하라. 이 책의 번호라면 대상 번호를 고쳐라."),
    (": no ", "없는 대상: 이 책의 정의·표 등을 가리키면 번호를 고치고, 다른 책의 번호라면 위와 같이 외부 번호로 표시하라."),
    ("skips missing", "범위: 범위 사이의 번호가 모두 있어야 한다. 범위를 목록으로 바꾸거나 번호를 고쳐라."),
    ("the link goes to", "링크: 링크 글자가 가리키는 대상과 href가 다르다. 둘 중 하나를 고쳐라."),
    ("new chapter file", "새 장: 새 장은 전환 커밋 위의 통합 브랜치에서 새 번호로 쓴다(docs/restructure.md)."),
    ("missing anchor", "앵커: href의 #id가 대상 페이지에 없다."),
]


def advice(problems):
    """Fix-it lines for the kinds of problems present."""
    return [hint for key, hint in ADVICE if any(key in p for p in problems)]


def mention_dict(m):
    d = asdict(m)
    d.pop("atoms")
    d["keys"] = [list(k) for k in m.keys]
    return d


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 on unresolved internal mentions")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--list", choices=["targets", "mentions", "external", "suspects"])
    ap.add_argument("--page", help="limit --list to one page")
    ap.add_argument("--json", help="write the graph to this file")
    ap.add_argument("--root", default=ROOT, help="project root holding course/ and docs/")
    args = ap.parse_args(argv)
    g = Graph(read_pages(os.path.join(args.root, "course")),
              load_map(os.path.join(args.root, "docs", "renumber-map.json")),
              load_exclusions(os.path.join(args.root, "docs", "renumber-exclusions.json")))
    if args.list:
        rows = {"targets": g.targets, "mentions": g.internal(), "external": g.external(),
                "suspects": g.suspects()}[args.list]
        for r in rows:
            if args.page and r.page != args.page:
                continue
            if isinstance(r, Target):
                print(f"{r.page}:{r.line}\t{r.kind}\t{r.label}{r.suffix}\t#{r.anchor}")
            else:
                why = f"\t[{r.external}]" if r.external else ""
                print(f"{r.page}:{r.line}\t{r.kind}\t{r.text}{why}\t…{r.before[-30:]}⟨{r.text}⟩{r.after[:15]}…")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"stats": g.stats(), "targets": [dict(asdict(t), atom=None) for t in g.targets],
                       "mentions": [mention_dict(m) for m in g.mentions]}, f, ensure_ascii=False, indent=1)
    if args.stats or not (args.list or args.json or args.check):
        print(json.dumps(g.stats(), ensure_ascii=False, indent=1))
    if args.check:
        probs = g.problems()
        for w in g.warnings:
            print("WARN", w)
        for p in probs:
            print("FAIL", p)
        for hint in advice(probs):
            print("HOW", hint)
        s = g.stats()
        print(f"references: {s['targets_total']} targets, {s['internal_total']} internal mentions, "
              f"{s['external_total']} external numbers, {len(probs)} problems")
        return 1 if probs else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
