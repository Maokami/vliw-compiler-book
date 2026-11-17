#!/usr/bin/env python3
"""Apply docs/renumber-map.json to the book in place: rename pages, renumber mentions, fix links.

Run from the project root:

  python3 tools/restructure.py --dry-run                  # report every change, write nothing
  python3 tools/restructure.py --dry-run --report OUT.md  # the same report as a file
  python3 tools/restructure.py                            # git mv + rewrite, after the checks pass
  python3 tools/restructure.py --root SCRATCH --no-git    # try it on a copy of the project
  python3 tools/restructure.py --update-suspects          # rewrite docs/renumber-suspects.json after a review

Every number is located once by tools/refgraph.py (labels and mentions) and every
replacement is computed from the original text, so the substitution is simultaneous:
"9장" becomes "13장" and is never read again as a new 13 or as the new 9.

Before writing, the script compares the graph before and after the change:
each target keeps its kind, local number and id; each internal mention points at the
same target (chapter slug, kind, local number) as before; each external number
("Aho 외의 10.4절", "이전 판 8장") keeps its text. Any difference stops the run.

The sidebar list (CHAPTERS in course/assets/course.js) gets the new file names and
number labels of the current edition; its part names, order and the entries of new
chapters are manual work.

Mentions that look like citations of another book ("suspects") are compared with the
reviewed list in docs/renumber-suspects.json. A new suspect whose number the
conversion would change stops the run (dry-run included): it may be another book's
number that the context rules do not know.

Numbers of other books, part names (제N부), bridge sentences and the table of
contents are not rewritten; the report lists them as manual work.
Standard library only.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refgraph as rg  # noqa: E402

SUSPECTS = os.path.join("docs", "renumber-suspects.json")
COURSE_JS = os.path.join("course", "assets", "course.js")
# files that name the old pages on purpose: the alias table and its tests, records of past work
KEEP_OLD_NAMES = {"docs/page-aliases.json", "tests/page-aliases.test.mjs", "tests/alias-ui.mjs",
                  "tests/test_chapters.py", "docs/handoff-remove-python.md", "docs/report-remove-python.md"}
# particles whose form depends on whether the word before ends in a consonant
TO_CONSONANT = [("는", "은"), ("가", "이"), ("를", "을"), ("와", "과"), ("로", "으로")]
TO_VOWEL = [("은", "는"), ("을", "를"), ("과", "와"), ("으로", "로")]
NEUTRAL = ("의", "에", "도", "만", "까지", "부터", "처럼", "보다", "마다", "뿐", "조차", "이나", "이라")
VOWEL_LETTERS = set("ABCDEFGHIJKOPQSTUVWXYZ")   # letter names that end in a vowel (not L, M, N, R)


def is_letter(label):
    return bool(re.fullmatch(r"[A-Z]", label))


def chapter_text(label):
    return f"부록 {label}" if is_letter(label) else f"{label}장"


def ends_in_consonant(text):
    last = text[-1]
    if "가" <= last <= "힣":
        return (ord(last) - 0xAC00) % 28 != 0
    if last.isdigit():
        return last in "013678"   # 영, 일, 삼, 육, 칠, 팔
    return last not in VOWEL_LETTERS


class Plan:
    """The renumbering read from docs/renumber-map.json."""

    def __init__(self, renumber):
        self.map = renumber
        entries = renumber.get("chapters", [])
        self.entries = entries
        self.problems = []
        for i, e in enumerate(entries):
            lacks = [k for k in ("slug", "to", "new") if not e.get(k)] + (["old"] if e.get("from") and not e.get("old") else [])
            if lacks:
                self.problems.append(f"chapters[{i}] has no {', '.join(lacks)}")
        if self.problems or not entries:
            self.problems = self.problems or ["no chapters in the map"]
            self.numbers, self.renames, self.slug_new = {}, {}, {}
            return
        self.numbers = {e["old"]: e["new"] for e in entries if e.get("from")}
        self.renames = {e["from"]: e["to"] for e in entries if e.get("from") and e["from"] != e["to"]}
        self.slug_new = {e["slug"]: e["new"] for e in entries}
        slugs = [e["slug"] for e in entries]
        if len(set(slugs)) != len(slugs):
            self.problems.append("two chapters share a slug")
        froms = [e["from"] for e in entries if e.get("from")]
        if len(set(froms)) != len(froms):
            self.problems.append("two chapters share an old file name")
        news = [e["new"] for e in entries]
        if len(set(news)) != len(news):
            self.problems.append("two chapters share a new number")
        olds = [e["old"] for e in entries if e.get("from")]
        if len(set(olds)) != len(olds):
            self.problems.append("two chapters share an old number")
        tos = [e["to"] for e in entries]
        if len(set(tos)) != len(tos):
            self.problems.append("two chapters share a file name")
        for k, v in renumber.get("labels", {}).items():
            if self.numbers.get(k[:-2]) != v[:-2]:
                self.problems.append(f"labels {k} → {v} disagrees with chapters")

    def label(self, value, ns):
        """New chapter part for a chapter part read in numbering ns ('old' or 'new')."""
        return self.numbers.get(value, value) if ns == "old" else value

    def new_page(self, name):
        return self.renames.get(name, name)


def order_key(label):
    """Reading order: chapters by number, then appendices by letter."""
    return (0, int(label)) if label.isdigit() else (1, label)


# ---------------------------------------------------------------------------
# Edits
# ---------------------------------------------------------------------------
class Edits:
    def __init__(self):
        self.by_page = defaultdict(list)   # page -> [(start, end, text, category, info)]
        self.manual = defaultdict(list)    # section -> [str]

    def add(self, page, start, end, text, category, info):
        self.by_page[page].append((start, end, text, category, info))

    def apply(self, sources):
        out = {}
        for page, src in sources.items():
            edits = sorted(self.by_page.get(page, []), key=lambda e: (e[0], e[1]))
            for (a1, b1, *_), (a2, b2, *_) in zip(edits, edits[1:]):
                if a2 < b1:
                    raise ValueError(f"{page}: overlapping edits at {a1}–{b1} and {a2}–{b2}")
            for a, b, text, *_ in reversed(edits):
                src = src[:a] + text + src[b:]
            out[page] = src
        return out


INLINE_TAG = re.compile(r"</?(?:a|b|em|strong|span|i|cite|code|sub|sup)\b[^>]*>")


def particle_edit(src, end, consonant):
    """Edit that makes the particle after src[:end] agree with the new ending, or a warning.

    Inline tags between the word and the particle (<a …>부록 B</a>를) are skipped."""
    m = INLINE_TAG.match(src, end)
    while m:
        end = m.end()
        m = INLINE_TAG.match(src, end)
    for old, new in (TO_CONSONANT if consonant else TO_VOWEL):
        if src.startswith(old, end):
            return (end, end + len(old), new), None
    nxt = src[end:end + 2]
    if nxt[:1] and "가" <= nxt[0] <= "힣" and not nxt.startswith(NEUTRAL):
        return None, f"조사 확인: 뒤 글자 {nxt!r}"
    return None, None


def plan_edits(graph, plan):
    ed = Edits()
    for t in graph.targets:
        new = plan.label(t.chap, graph.ns_of[t.page])
        if t.kind == "chapter":
            old_text = graph.sources[t.page][t.span[0]:t.span[1]]
            want = chapter_text(new)
            if old_text != want:
                ed.add(t.page, t.span[0], t.span[1], want, "label", f"{t.kind} {old_text} → {want}")
        elif new != t.chap:
            ed.add(t.page, t.atom.start, t.atom.end, new, "label", f"{t.kind} {t.label} → {new}.{t.local}")
    for m in graph.mentions:
        if m.external:
            continue
        if m.kind == "link":
            link_edit(ed, graph, plan, m)
        else:
            mention_edit(ed, graph, plan, m)
    return ed


def link_edit(ed, graph, plan, m):
    value = m.atoms[0].value
    target, sep, frag = value.partition("#")
    if target in plan.renames:
        new = plan.renames[target] + sep + frag
        raw = graph.sources[m.page][m.atoms[0].start:m.atoms[0].end]
        ed.add(m.page, m.atoms[0].start, m.atoms[0].end, raw.replace(target, plan.renames[target], 1),
               "link", f"href {value} → {new}")


def mention_edit(ed, graph, plan, m):
    ns = graph.ns_of[m.page]
    src = graph.sources[m.page]
    news = [plan.label(c, ns) for c, _, _ in m.items]
    olds = [c for c, _, _ in m.items]
    if news == olds:
        return
    if m.kind == "chapter" and m.form != "col":
        kinds_old = {is_letter(c) for c in olds}
        kinds_new = {is_letter(c) for c in news}
        if kinds_old != kinds_new:
            # 부록 B → 8장: the whole phrase changes, and so may the particle after it
            if len(m.items) != 1 or m.span == (-1, -1):
                ed.manual["kind"].append(f"{m.page}:{m.line}: '{m.text}' — 장과 부록이 섞인 목록이라 바꾸지 않음")
                return
            want = news[0] if m.column == "장" else chapter_text(news[0])
            ed.add(m.page, m.span[0], m.span[1], want, "kind", f"{m.text} → {want}")
            fix, warn = particle_edit(src, m.span[1], ends_in_consonant(want)) if want != news[0] else (None, None)
            note = f"{m.page}:{m.line}: …{m.before[-25:]}⟨{m.text}⟩{m.after[:12]}… → {want}"
            if fix:
                ed.add(m.page, *fix, "particle", f"{m.text}{src[fix[0]:fix[1]]} → {want}{fix[2]}")
                note += f" (조사 {src[fix[0]:fix[1]]} → {fix[2]})"
            if warn:
                note += f" ({warn})"
            ed.manual["kind"].append(note)
            return
    for atom, old, new in zip(m.atoms, olds, news):
        if old != new:
            ed.add(m.page, atom.start, atom.end, new, "mention", f"{m.text}: {old} → {new}")


# ---------------------------------------------------------------------------
# Before/after correspondence
# ---------------------------------------------------------------------------
def by_page(items, rename=lambda n: n):
    out = defaultdict(list)
    for x in items:
        out[rename(x.page)].append(x)
    return out


def compare(before, after, plan):
    """Problems where the converted book does not mean what the original meant."""
    probs = list(after.problems())
    rename = plan.new_page
    missing = {rename(p) for p in before.pages} - set(after.pages)
    probs += [f"page {p} is missing after the conversion" for p in sorted(missing)]
    bt, at = by_page(before.targets, rename), by_page(after.targets)
    for page in sorted(set(bt) | set(at)):
        xs, ys = bt.get(page, []), at.get(page, [])
        if len(xs) != len(ys):
            probs.append(f"{page}: {len(xs)} targets before, {len(ys)} after")
            continue
        for x, y in zip(xs, ys):
            want = plan.label(x.chap, before.ns_of[x.page])
            if (x.kind, x.local, x.suffix, x.anchor, x.slug) != (y.kind, y.local, y.suffix, y.anchor, y.slug) \
                    or y.chap != want:
                probs.append(f"{page}:{y.line}: target {x.kind} {x.label} became {y.kind} {y.label}")
    bm, am = by_page(before.mentions, rename), by_page(after.mentions)
    for page in sorted(set(bm) | set(am)):
        xs, ys = bm.get(page, []), am.get(page, [])
        if len(xs) != len(ys):
            probs.append(f"{page}: {len(xs)} mentions before, {len(ys)} after")
            continue
        for x, y in zip(xs, ys):
            where = f"{page}:{y.line}: {x.text!r} → {y.text!r}"
            if bool(x.external) != bool(y.external):
                probs.append(f"{where}: external {x.external or '-'} became {y.external or '-'}")
            elif x.external:
                if x.text != y.text:
                    probs.append(f"{where}: an external number changed")
            elif x.keys != y.keys:
                probs.append(f"{where}: pointed at {x.keys}, now at {y.keys}")
    return probs


# ---------------------------------------------------------------------------
# Manual work list
# ---------------------------------------------------------------------------
RELATIVE = re.compile(r"(?:다음|앞|이전|뒤|지난)" + rg.SP + r"?(?:의" + rg.SP + r")?(?:두|세|네|몇)?" + rg.SP
                      + r"?장(?![치점면애])|이" + rg.SP + r"부록|두" + rg.SP + r"부록")
PART = re.compile(r"제" + rg.SP + r"?\d부")
FROM = re.compile(r"^(?:부터|이후|이상)")
UPTO = re.compile(r"^(?:까지|이전|이하)")


def chapter_order(graph, plan, page, when):
    """Reading position of a page before or after the conversion (None for non-chapters)."""
    for e in plan.entries:
        if when == "before" and e.get("from") == page:
            return order_key(e["old"])
        if when == "after" and e.get("to") == plan.new_page(page):
            return order_key(e["new"])
    return None


def manual_items(before, after, plan, edits, root):
    man = edits.manual
    slug_entry = {e["slug"]: e for e in plan.entries}
    # part names and 제N부
    planned_part = {}
    for p in plan.map.get("parts", {}).get("planned", []):
        for c in p["chapters"]:
            planned_part[c] = p["part"]
    for name, page in before.pages.items():
        for el in page.elements:
            if "chapter-no" in page.classes(el):
                text = page.body.text[el.flat[0]:el.flat[1]].strip()
                e = slug_entry.get(rg.page_slug(name))
                hint = f" → 계획: {planned_part.get(e['new'], '?')}" if e else ""
                man["parts"].append(f"{name}:{page.line(el.raw[0])}: 부 이름표 '{text}'{hint}")
        for m in PART.finditer(page.body.text):
            if any(m.start() >= el.flat[0] and m.end() <= el.flat[1] for el in page.elements
                   if "chapter-no" in page.classes(el)):
                continue
            line = page.line(page.body.pos[m.start()])
            ctx = page.body.text[max(0, m.start() - 20):m.end() + 40].replace("\n", " ")
            man["parts"].append(f"{name}:{line}: …{ctx}…")
    # relative references whose neighbour changes ("다음 장"), and "이 부록" in an appendix that becomes a chapter
    seq_b = sorted((order_key(e["old"]), e["slug"]) for e in plan.entries if e.get("from"))
    seq_a = sorted((order_key(e["new"]), e["slug"]) for e in plan.entries)

    def neighbours(seq, slug):
        names = [s for _, s in seq]
        i = names.index(slug)
        return (names[i - 1] if i else None, names[i + 1] if i + 1 < len(names) else None)

    for name, page in before.pages.items():
        e = slug_entry.get(rg.page_slug(name))
        if not e or not e.get("from"):
            continue
        moved = neighbours(seq_b, e["slug"]) != neighbours(seq_a, e["slug"])
        promoted = is_letter(e["old"]) != is_letter(e["new"])
        for m in RELATIVE.finditer(page.body.text):
            if "부록" in m.group(0) and not promoted or "부록" not in m.group(0) and not moved:
                continue
            line = page.line(page.body.pos[m.start()])
            ctx = page.body.text[max(0, m.start() - 25):m.end() + 25].replace("\n", " ")
            man["relative"].append(f"{name}:{line}: …{ctx}…")
    # ranges and reading paths whose set of chapters changes
    old_seq = [e["old"] for e in sorted((e for e in plan.entries if e.get("from")), key=lambda e: order_key(e["old"]))]
    new_seq = sorted(plan.slug_new.values(), key=order_key)

    def changed_range(lo, hi):
        """Chapters a range [lo, hi] (None = open end) gains or loses when mapped to the new numbering."""
        old_set = [c for c in old_seq if (lo is None or order_key(c) >= order_key(lo))
                   and (hi is None or order_key(c) <= order_key(hi))]
        image = {plan.numbers[c] for c in old_set}
        nlo, nhi = (plan.numbers[lo] if lo else None), (plan.numbers[hi] if hi else None)
        new_set = {c for c in new_seq if (nlo is None or order_key(c) >= order_key(nlo))
                   and (nhi is None or order_key(c) <= order_key(nhi))}
        return sorted(new_set - image, key=order_key), sorted(image - new_set, key=order_key)

    def note(m, what, lo, hi):
        gain, lose = changed_range(lo, hi)
        if gain or lose:
            extra = (f" 새로 들어오는 장 {', '.join(gain)}" if gain else "") + (f" 빠지는 장 {', '.join(lose)}" if lose else "")
            man["ranges"].append(f"{m.page}:{m.line}: …{m.before[-25:]}⟨{m.text}⟩{m.after[:15]}… {what}:{extra}")

    chapter_mentions = [m for m in before.internal() if m.kind == "chapter" and before.ns_of[m.page] == "old"
                        and m.items and all(c in plan.numbers for c, _, _ in m.items)]
    paired = set()
    for k, m in enumerate(chapter_mentions):
        olds = [c for c, _, _ in m.items]
        for i, j in m.ranges:
            note(m, f"범위 {olds[i]}–{olds[j]}장", olds[i], olds[j])
        if "→" in m.text and any(plan.numbers[c] != c for c in olds):
            man["ranges"].append(f"{m.page}:{m.line}: …{m.before[-25:]}⟨{m.text}⟩{m.after[:15]}… 읽기 경로")
        nxt = chapter_mentions[k + 1] if k + 1 < len(chapter_mentions) else None
        if FROM.match(m.after) and nxt and nxt.page == m.page and m.after.startswith("부터") \
                and UPTO.match(nxt.after) and nxt.flat[0] - m.flat[1] < 12:
            note(m, f"범위 {olds[-1]}장부터 {nxt.items[0][0]}장까지", olds[-1], nxt.items[0][0])
            paired.add(id(nxt))
        elif FROM.match(m.after):
            note(m, f"열린 범위 {olds[-1]}장{m.after[:2]}", olds[-1], None)
        elif UPTO.match(m.after) and id(m) not in paired:
            note(m, f"열린 범위 {olds[0]}장{m.after[:2]}", None, olds[0])
        # "7장까지의 …" in chapter 8: the chapter just before this page is no longer 7
        e = slug_entry.get(rg.page_slug(m.page))
        if e and e.get("from") and UPTO.match(m.after) and olds[-1] in old_seq:
            k_old = old_seq.index(e["old"])
            if k_old and old_seq[k_old - 1] == olds[-1] and plan.numbers[olds[-1]] != \
                    new_seq[new_seq.index(e["new"]) - 1]:
                man["ranges"].append(f"{m.page}:{m.line}: …{m.before[-25:]}⟨{m.text}⟩{m.after[:15]}… "
                                     f"이 장 바로 앞까지를 뜻하던 범위(새 번호에서는 앞 장이 "
                                     f"{new_seq[new_seq.index(e['new']) - 1]}장)")
    # references whose direction flips (an earlier chapter becomes a later one)
    flips = Counter()
    examples = {}
    for x in before.internal():
        if x.kind == "link" or not x.keys:
            continue
        src_b, src_a = chapter_order(before, plan, x.page, "before"), chapter_order(before, plan, x.page, "after")
        if src_b is None or src_a is None:
            continue
        for slug, *_ in x.keys:
            e = slug_entry.get(slug)
            if not e or not e.get("from") or e["from"] == x.page:
                continue
            tb, ta = order_key(e["old"]), order_key(e["new"])
            if tb < src_b and ta > src_a:
                key = (plan.new_page(x.page), e["to"])
                flips[key] += 1
                examples.setdefault(key, f"{x.page}:{x.line} '{x.text}'")
    for (p, t), n in sorted(flips.items()):
        man["direction"].append(f"{p} → {t}: 앞 장을 가리키던 언급 {n}곳이 뒤 장을 가리키게 됨 (예: {examples[(p, t)]})")
    # sections that move to another file by hand
    moves = [(step["id"], step["moves"]["slug"], section) for step in plan.map.get("manual", [])
             if step.get("moves") for section in step["moves"]["sections"]]
    after_targets = {(t.slug, t.kind, t.local): t for t in after.targets}
    for step, slug, section in moves:
        inside = [t for t in before.targets if t.slug == slug and section in t.within]
        keys = {(t.slug, t.kind, t.local) for t in inside}
        for t in inside:
            y = after_targets.get((t.slug, t.kind, t.local))
            man[step].append(f"대상 {t.kind} {t.label} → 변환 뒤 {y.label if y else '?'} ({t.page}:{t.line}, #{t.anchor or section})")
        anchors = {t.anchor for t in inside if t.anchor} | {section}
        for x in before.internal():
            if x.kind == "link":
                if any(k[0] == slug and k[2] in anchors for k in x.keys):
                    man[step].append(f"링크 {x.page}:{x.line} '{x.atoms[0].value}' ('{x.text[:30]}')")
            elif any(k in keys for k in x.keys):
                man[step].append(f"언급 {x.page}:{x.line} '{x.text}'")
    # other files that name the renamed pages
    skip_dirs = {".git", "node_modules", "build", "dist", ".wrangler", "artifact-reviews"}
    own = {"docs/renumber-map.json", "docs/renumber-exclusions.json", "docs/renumber-suspects.json",
           "docs/restructure.md", "tools/refgraph.py", "tools/restructure.py", "tests/test_refgraph.py"}
    own |= KEEP_OLD_NAMES
    names = sorted(plan.renames)
    pat = re.compile("|".join(re.escape(n) for n in names))
    chapters_lines = range(0)   # lines of the CHAPTERS literal, which this script rewrites
    js_path = os.path.join(root, COURSE_JS)
    if os.path.exists(js_path):
        js = rg.read_text(js_path)
        try:
            a, b = chapters_literal(js)[1]
            chapters_lines = range(js.count("\n", 0, a) + 1, js.count("\n", 0, b) + 2)
        except ValueError:
            pass
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for fn in filenames:
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, root)
            if rel.startswith("course" + os.sep) and rg.BOOK_PAGE.match(fn):
                continue  # rewritten by this script
            if rel in own:
                continue
            if not fn.endswith((".js", ".mjs", ".py", ".json", ".md", ".yml", ".yaml", ".html", ".txt", ".toml", ".sql")):
                continue
            try:
                text = rg.read_text(path)
            except (UnicodeDecodeError, OSError):
                continue
            hits = [(i + 1, line.strip()) for i, line in enumerate(text.split("\n")) if pat.search(line)
                    and not (rel == COURSE_JS and i + 1 in chapters_lines)]
            if len(hits) > 6:
                man["files"].append(f"{rel}: {len(hits)}줄 (예: {hits[0][0]}행 {hits[0][1][:70]})")
            else:
                man["files"] += [f"{rel}:{i}: {line[:110]}" for i, line in hits]
    # numbers in widget code, and in the bibliography notes that readers see (refs.js), where a
    # chapter may be this book's or the cited book's; cite-index.js is regenerated
    changed_parts = {c for c, n in plan.numbers.items() if c != n}
    assets = os.path.join(root, "course", "assets")
    if os.path.isdir(assets):
        for fn in sorted(os.listdir(assets)):
            if not fn.endswith(".js") or fn == "cite-index.js":
                continue
            key = "refs" if fn == "refs.js" else "assets"
            for i, line in enumerate(rg.read_text(os.path.join(assets, fn)).split("\n")):
                for m in rg.MENTION.finditer(line):
                    if set(rg.chapter_parts(m)) & changed_parts:
                        ctx = " ".join(line[max(0, m.start() - 30):m.end() + 15].split())
                        man[key].append(f"course/assets/{fn}:{i + 1}: '{m.group(0)}' …{ctx}…")
    # dotted numbers of renumbered chapters that are neither labels nor mentions
    changed = {c for c, n in plan.numbers.items() if c != n}
    for name, num, ctx, line in before.bare_numbers(changed):
        man["bare"].append(f"{name}:{line}: '{num}' …{ctx}…")
    # Lean paths stay with the old chapter numbers (decision 5 of the plan)
    lean = Counter()
    for name, page in before.pages.items():
        for m in re.finditer(r"Vliw/Ch(\d\d)", page.body.text):
            if str(int(m.group(1))) in plan.numbers and plan.numbers[str(int(m.group(1)))] != str(int(m.group(1))):
                lean[(name, m.group(0))] += 1
    for (name, path), n in sorted(lean.items()):
        man["lean"].append(f"{name}: {path} {n}곳 (옛 번호 유지)")
    return man


# ---------------------------------------------------------------------------
# course.js CHAPTERS: the sidebar list gets the new file names and number labels
# ---------------------------------------------------------------------------
JS_START = re.compile(r"\bvar CHAPTERS\s*=\s*")
# the grammar of course/tools/chapters.py: double-quoted strings, bare keys, true/false
JS_TOKEN = re.compile(r'\s+|"(?:[^"\\\n]|\\.)*"|[\[\]{},:]|true\b|false\b|[A-Za-z_$][\w$]*(?=\s*:)')


@dataclass
class JsString:
    value: str
    start: int      # offsets of the quoted token in course.js
    end: int


def chapters_literal(text):
    """(groups, (start, end)) of the CHAPTERS literal; every string keeps its offsets in text.

    groups: [{"part": JsString, "items": [[file, label, title]], "collapsed": bool}]"""
    start = JS_START.search(text)
    if not start or not text.startswith("[", start.end()):
        raise ValueError("CHAPTERS array not found")
    tokens, pos, depth = [], start.end(), 0
    while True:
        m = JS_TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"unexpected text in CHAPTERS at offset {pos}")
        pos = m.end()
        if m.group().isspace():
            continue
        tokens.append(m)
        depth += (m.group() in ("[", "{")) - (m.group() in ("]", "}"))
        if depth == 0:
            break

    def value(i) -> Tuple[Any, int]:
        tok = tokens[i].group()
        if tok in ("[", "{"):
            close = "]" if tok == "[" else "}"
            items, keys = [], []
            i += 1
            while tokens[i].group() != close:
                if tok == "{":
                    key = tokens[i].group()
                    if key in ("[", "{", "]", "}", ",", ":") or tokens[i + 1].group() != ":":
                        raise ValueError(f"unexpected key {key!r} in CHAPTERS")
                    keys.append(json.loads(key) if key.startswith('"') else key)
                    i += 2
                item, i = value(i)
                items.append(item)
                if tokens[i].group() == ",":
                    i += 1
                    if tokens[i].group() == close:
                        raise ValueError("trailing comma in CHAPTERS")
                elif tokens[i].group() != close:
                    raise ValueError(f"unexpected {tokens[i].group()!r} in CHAPTERS")
            return (dict(zip(keys, items)) if tok == "{" else items), i + 1
        if tok.startswith('"'):
            return JsString(json.loads(tok), tokens[i].start(), tokens[i].end()), i + 1
        if tok in ("true", "false"):
            return tok == "true", i + 1
        raise ValueError(f"unexpected {tok!r} in CHAPTERS")

    groups, _ = value(0)
    for g in groups:
        if not (isinstance(g, dict) and set(g) <= {"part", "items", "collapsed"} and isinstance(g.get("part"), JsString)
                and isinstance(g.get("items"), list) and isinstance(g.get("collapsed", False), bool)
                and all(isinstance(it, list) and len(it) == 3 and all(isinstance(x, JsString) for x in it)
                        for it in g["items"])):
            raise ValueError("malformed CHAPTERS group")
    return groups, (start.end(), tokens[-1].end())


def chapters_shape(groups, plan=None):
    """(part, collapsed, [(file, label, title)]) per group; with plan, the current edition as converted."""
    by_from = {e["from"]: e for e in plan.entries if e.get("from")} if plan else {}
    out = []
    for g in groups:
        items = []
        for f, label, title in g["items"]:
            e = None if g.get("collapsed") else by_from.get(f.value)
            items.append((e["to"], e["new"], title.value) if e else (f.value, label.value, title.value))
        out.append((g["part"].value, g.get("collapsed", False), items))
    return out


class ChaptersJs:
    """The CHAPTERS rewrite: new file names and labels for the current-edition items.

    Part names, the order of the items and the entries of new chapters stay as they are."""

    def __init__(self, root, plan):
        self.path = os.path.join(root, COURSE_JS)
        self.edits, self.problems, self.before, self.after, self.groups = [], [], None, None, []
        if not os.path.exists(self.path):
            return
        self.before = rg.read_text(self.path)
        try:
            self.groups, _ = chapters_literal(self.before)
        except ValueError as e:
            self.problems.append(f"course.js: {e}")
            return
        by_from = {e["from"]: e for e in plan.entries if e.get("from")}
        listed = set()
        for g in self.groups:
            if g.get("collapsed"):
                continue  # the previous edition keeps its own file names and numbers
            for f, label, _ in g["items"]:
                e = by_from.get(f.value)
                if not e:
                    continue
                listed.add(f.value)
                if label.value != e["old"]:
                    self.problems.append(f"course.js: CHAPTERS labels {f.value} {label.value!r}, the map says {e['old']!r}")
                    continue
                if e["to"] != f.value:
                    self.edits.append((f.start, f.end, json.dumps(e["to"]), f"{f.value} → {e['to']}"))
                if e["new"] != label.value:
                    self.edits.append((label.start, label.end, json.dumps(e["new"]),
                                       f"{e['to']} 라벨 {label.value} → {e['new']}"))
        for name in sorted(set(plan.renames) - listed):
            self.problems.append(f"course.js: renamed page {name} is not in the current-edition CHAPTERS")
        text = self.before
        for a, b, new, _ in sorted(self.edits, reverse=True):
            text = text[:a] + new + text[b:]
        self.after = text
        self.problems += self.check(plan)

    def check(self, plan):
        """The rewritten list must be the original with the map's names and labels, and nothing else."""
        before, text = self.before or "", self.after or ""
        try:
            after, (a2, b2) = chapters_literal(text)
            (a1, b1) = chapters_literal(before)[1]
        except ValueError as e:
            return [f"course.js after the conversion: {e}"]
        probs = []
        if chapters_shape(self.groups, plan) != chapters_shape(after):
            probs.append("course.js: CHAPTERS after the conversion is not the original with the map's names and labels")
        if before[:a1] != text[:a2] or before[b1:] != text[b2:]:
            probs.append("course.js: text outside CHAPTERS changed")
        return probs

    def manual(self, plan):
        """Part names, order and new entries: what the conversion leaves to a person."""
        if self.before is None:
            return ["course/assets/course.js가 없어 CHAPTERS를 바꾸지 않았다"]
        if self.after is None:
            return []
        groups = chapters_shape(chapters_literal(self.after)[0])
        now = " / ".join(f"{part}({', '.join(label or file for file, label, _ in items)})"
                         for part, collapsed, items in groups if not collapsed)
        planned = " / ".join(f"{p['part']}({', '.join(p['chapters'])})" for p in plan.map.get("parts", {}).get("planned", []))
        out = [f"변환 뒤 CHAPTERS의 무리(부 이름은 그대로): {now}", f"계획한 부: {planned}"]
        for e in plan.entries:
            if not e.get("from"):
                out.append(f'새 장 항목 더하기: ["{e["to"]}", "{e["new"]}", "{e.get("title", "")}"]')
        return out


# ---------------------------------------------------------------------------
# Suspects: internal mentions that look like citations, against the reviewed list
# ---------------------------------------------------------------------------
def load_suspects(path):
    return json.loads(rg.read_text(path)).get("suspects", []) if os.path.exists(path) else []


def write_suspects(path, graph):
    head = ("restructure.py가 읽는 suspects 기준 목록이다. suspect는 바로 앞 40자 안에 영어 이름·판·책·논문·보고서·명세·"
            "문서가 있어 다른 책의 인용처럼 보이지만 이 책의 대상으로 해석된 언급이다(refgraph.py --list suspects). "
            "변환(--dry-run 포함)은 이 목록에 없는 새 suspect의 번호가 변환으로 바뀌면 멈춘다. 새 suspect가 이 책의 "
            "번호인지 문맥으로 확인한 뒤에만 python3 tools/restructure.py --update-suspects로 다시 쓴다. "
            "before는 언급 바로 앞 20자(공백 정리)이고, page·text·before가 같으면 같은 suspect다.")
    rows = [json.dumps(rg.suspect_key(m), ensure_ascii=False) for m in graph.suspects()]
    with open(path, "w", encoding="utf-8") as f:
        f.write('{\n  "description": ' + json.dumps(head, ensure_ascii=False) + ',\n  "suspects": [\n    '
                + ",\n    ".join(rows) + "\n  ]\n}\n")
    return len(rows)


def suspect_rows(graph, plan, baseline):
    """[(mention, new, changes)] for every suspect, and the new ones whose numbers the conversion changes."""
    known = Counter((s["page"], s["text"], s["before"]) for s in baseline)
    rows, risky = [], []
    for m in graph.suspects():
        k = rg.suspect_key(m)
        k = (k["page"], k["text"], k["before"])
        new = known[k] == 0
        if not new:
            known[k] -= 1
        changes = any(plan.label(c, graph.ns_of[m.page]) != c for c, _, _ in m.items)
        rows.append((m, new, changes))
        if new and changes:
            risky.append(m)
    return rows, risky


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
MANUAL_TITLES = [
    ("kind", "부록 → 장으로 바뀐 언급(문장과 조사 확인)"),
    ("parts", "부 이름표와 '제N부' 언급"),
    ("chapters", "course.js CHAPTERS: 부 이름·장 순서·새 장 항목(파일명과 숫자 라벨은 변환이 바꿈)"),
    ("relative", "상대 참조('다음 장', '이 부록' 등)"),
    ("ranges", "범위·읽기 경로·열린 범위(번호는 바뀌었으나 뜻 확인 필요)"),
    ("direction", "앞뒤가 바뀐 참조"),
    ("move-11.6", "수작업 단계 move-11.6: 15.6절(현 11.6절)을 부록 B로 옮길 때 다시 매길 대상과 언급"),
    ("move-A2-A3", "수작업 단계 move-A2-A3: 부록 A의 A.2–A.3절에서 11장으로 옮길 대상과 언급"),
    ("bare", "번호 바뀌는 장의 점 숫자 가운데 언급으로 읽지 않은 것(외부 번호·수치인지 확인)"),
    ("files", "책 밖 파일의 옛 파일명"),
    ("assets", "위젯 코드 안의 번호"),
    ("refs", "참고문헌 자료 refs.js의 장·절 언급(내부·외부 확인 필요: 이 책의 장이면 손으로 고친다)"),
    ("lean", "Lean 경로(결정 5: 바꾸지 않음)"),
]


def report(before, after, plan, edits, manual, probs, extra, js=None, suspects=()):
    lines = ["# 번호 변환 dry-run 보고서", ""]
    lines.append(f"- 명세: docs/renumber-map.json (state: {plan.map.get('state')})")
    s = before.stats()
    lines.append(f"- 변환 전: 대상 {s['targets_total']}, 내부 언급 {s['internal_total']}, 외부 번호 {s['external_total']}")
    if after is not None:
        a = after.stats()
        lines.append(f"- 변환 뒤: 대상 {a['targets_total']}, 내부 언급 {a['internal_total']}, 외부 번호 {a['external_total']}")
    lines.append(f"- 전후 대응 검사: {'통과' if not probs else f'실패 {len(probs)}건'}")
    lines += [f"  - {p}" for p in probs[:50]]
    lines += extra
    lines += ["", "## 개명", ""]
    lines += [f"- `{a}` → `{b}`" for a, b in sorted(plan.renames.items())]
    cats = Counter()
    per_page = defaultdict(Counter)
    for page, es in edits.by_page.items():
        for e in es:
            cats[e[3]] += 1
            per_page[page][e[3]] += 1
    lines += ["", "## 바뀌는 곳", "", f"합계 {sum(cats.values())}: " + ", ".join(f"{k} {v}" for k, v in sorted(cats.items())), ""]
    lines.append("| 파일 | 새 파일 | 라벨 | 언급 | 링크 | 부록→장 | 조사 | 외부(그대로) |")
    lines.append("|---|---|---|---|---|---|---|---|")
    ext = Counter(m.page for m in before.external())
    for page in sorted(before.pages):
        c = per_page.get(page, Counter())
        lines.append(f"| {page} | {plan.new_page(page)} | {c['label']} | {c['mention']} | {c['link']} | "
                     f"{c['kind']} | {c['particle']} | {ext[page]} |")
    lines += ["", "## course.js CHAPTERS", ""]
    if js is None or js.before is None:
        lines.append("- course/assets/course.js 없음")
    else:
        lines += [f"- {js.before.count(chr(10), 0, a) + 1} `{js.before[a:b]}` → `{new}` — {info}"
                  for a, b, new, info in sorted(js.edits)] or ["- 바뀌는 곳 없음"]
    lines += ["", "## 외부 번호(바꾸지 않음)", ""]
    for m in before.external():
        lines.append(f"- {m.page}:{m.line} [{m.external}] …{m.before[-28:]}⟨{m.text}⟩{m.after[:10]}…")
    lines += ["", "## 인용처럼 보이는 내부 언급(suspects)", "",
              "[새것]은 docs/renumber-suspects.json에 없는 것, [번호 바뀜]은 변환이 번호를 바꾸는 것이다. "
              "[새것][번호 바뀜]이 하나라도 있으면 변환이 멈춘다. 이 책의 번호인지 다른 책의 번호인지 확인하라.", ""]
    for m, new, changes in suspects:
        flags = ("[새것]" if new else "") + ("[번호 바뀜]" if changes else "")
        lines.append(f"- {flags + ' ' if flags else ''}{m.page}:{m.line} …{m.before[-28:]}⟨{m.text}⟩{m.after[:10]}…")
    if not suspects:
        lines.append("- 없음")
    lines += ["", "## 수작업 목록", ""]
    for key, title in MANUAL_TITLES:
        items = manual.get(key, [])
        lines += [f"### {title} ({len(items)})", ""]
        lines += [f"- {x}" for x in items] or ["- 없음"]
        lines.append("")
    lines += ["### 그 밖의 수작업", ""]
    for step in plan.map.get("manual", []):
        lines.append(f"- {step['id']}: {step['step']} ({step.get('when', '')})")
    lines.append("- course/assets/cite-index.js: 변환 뒤 `python3 course/tools/build_index.py`로 다시 만든다.")
    lines += ["", "## 변경 목록(파일별)", ""]
    for page in sorted(edits.by_page):
        es = sorted(edits.by_page[page])
        lines += [f"### {page} → {plan.new_page(page)} ({len(es)})", ""]
        src = before.sources[page]
        pg = before.pages[page]
        for a, b, text, cat, info in es:
            lines.append(f"- {pg.line(a)} [{cat}] `{src[a:b]}` → `{text}` — {info}")
        lines.append("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def convert(sources, renumber, exclusions):
    """Convert page sources in memory. Returns (plan, before, edits, after_sources, after_exclusions, after, problems)."""
    plan = Plan(renumber)
    before = rg.Graph(sources, renumber, exclusions)
    edits = plan_edits(before, plan)
    converted = edits.apply(sources)
    after_sources = {plan.new_page(p): s for p, s in converted.items()}
    after_excl = [dict(e, page=plan.new_page(e["page"])) for e in exclusions]
    after = rg.Graph(after_sources, renumber, after_excl)
    return plan, before, edits, after_sources, after_excl, after, compare(before, after, plan)


SUSPECT_HOW = ("HOW 새 suspect: 다른 책의 번호라면 저자·판을 바로 앞에 쓰거나('Aho 외의 10.4절') "
               "docs/renumber-exclusions.json에 조각을 더한다. 이 책의 번호라면 확인한 뒤 "
               "python3 tools/restructure.py --update-suspects로 기준 목록을 다시 쓴다.")


def git_mv(root, a, b):
    subprocess.run(["git", "-C", root, "mv", os.path.join("course", a), os.path.join("course", b)], check=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--root", default=rg.ROOT, help="project root holding course/ and docs/")
    ap.add_argument("--map", help="renumber map (default ROOT/docs/renumber-map.json)")
    ap.add_argument("--dry-run", action="store_true", help="report the changes and write nothing")
    ap.add_argument("--report", help="also write the report to this file")
    ap.add_argument("--no-git", action="store_true", help="rename with os.rename instead of git mv")
    ap.add_argument("--update-suspects", action="store_true",
                    help="after reviewing the suspects, write them to docs/renumber-suspects.json and stop")
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    course = os.path.join(root, "course")
    map_path = args.map or os.path.join(root, "docs", "renumber-map.json")
    excl_path = os.path.join(root, "docs", "renumber-exclusions.json")
    suspects_path = os.path.join(root, SUSPECTS)
    renumber = rg.load_map(map_path)
    if renumber is None:
        print(f"no renumber map at {map_path}")
        return 2
    plan = Plan(renumber)
    if plan.problems:
        print("\n".join("MAP " + p for p in plan.problems))
        return 2
    if renumber.get("state") == "applied":
        print("the renumber map is already applied")
        return 2
    sources = rg.read_pages(course)
    missing = [a for a in plan.renames if a not in sources]
    clash = [b for b in plan.renames.values() if b in sources]
    if missing or clash:
        print(f"the tree is not in the old numbering: missing {missing}, already present {clash}")
        return 2
    exclusions = rg.load_exclusions(excl_path)
    first = rg.Graph(sources, renumber, exclusions)
    if first.problems():
        print("\n".join("FAIL " + p for p in first.problems()))
        print("\n".join("HOW " + h for h in rg.advice(first.problems())))
        print("fix the references before converting")
        return 1
    if args.update_suspects:
        n = write_suspects(suspects_path, first)
        print(f"wrote {n} suspects to {suspects_path}")
        return 0
    plan, before, edits, after_sources, after_excl, after, probs = convert(sources, renumber, exclusions)
    js = ChaptersJs(root, plan)
    probs = probs + js.problems
    rows, risky = suspect_rows(before, plan, load_suspects(suspects_path))
    manual = manual_items(before, after, plan, edits, root)
    manual["chapters"] = js.manual(plan)
    changed = Counter(e[3] for es in edits.by_page.values() for e in es)
    extra = [f"- 바뀐 번호: 라벨 {changed['label']}, 언급 {changed['mention'] + changed['kind']}, "
             f"링크 {changed['link']}, 조사 {changed['particle']}",
             f"- course.js CHAPTERS: {len(js.edits)}곳(파일명·숫자 라벨)",
             f"- suspects: {len(rows)} (기준에 없는 새것 {sum(new for _, new, _ in rows)}, "
             f"그 가운데 번호가 바뀌는 것 {len(risky)}{' → 변환 멈춤' if risky else ''})"]
    stop = [f"{m.page}:{m.line}: new suspect '{m.text}' (…{' '.join(m.before[-30:].split())}) "
            f"would be renumbered; check whether it is this book's number" for m in risky]
    text = report(before, after, plan, edits, manual, probs, extra, js, rows)
    if args.report:
        os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    if args.dry_run:
        if not args.report:
            sys.stdout.write(text)
        else:
            print(f"report: {args.report}")
            print("\n".join(x[2:] for x in extra))
            print(f"correspondence: {'ok' if not probs else f'{len(probs)} problems'}")
        if stop:
            print("\n".join("FAIL " + x for x in stop))
            print(SUSPECT_HOW)
        return 1 if probs or stop else 0
    if probs or stop:
        print("\n".join("FAIL " + p for p in probs + stop))
        if stop:
            print(SUSPECT_HOW)
        print("nothing was written")
        return 1
    for a, b in sorted(plan.renames.items()):
        if args.no_git:
            os.rename(os.path.join(course, a), os.path.join(course, b))
        else:
            git_mv(root, a, b)
    for page, src in after_sources.items():
        path = os.path.join(course, page)
        if rg.read_text(path) != src:
            with open(path, "w", encoding="utf-8") as f:
                f.write(src)
    if js.after is not None and js.after != js.before:
        with open(js.path, "w", encoding="utf-8") as f:
            f.write(js.after)
    if os.path.exists(excl_path):
        data = json.loads(rg.read_text(excl_path))
        data["exclusions"] = after_excl
        with open(excl_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
    text = rg.read_text(map_path)
    stamp = f'"state": "applied",\n  "applied": "{datetime.date.today().isoformat()}",'
    text, n = re.subn(r'"state":\s*"planned",', stamp, text, count=1)
    if not n:
        renumber["state"] = "applied"
        text = json.dumps(renumber, ensure_ascii=False, indent=2) + "\n"
    with open(map_path, "w", encoding="utf-8") as f:
        f.write(text)
    print("\n".join(x[2:] for x in extra))
    print(f"renamed {len(plan.renames)} pages; rewrote {len(edits.by_page)} pages and course.js; correspondence ok")
    print("next: python3 course/tools/build_index.py, then the manual list in the report")
    return 0


if __name__ == "__main__":
    sys.exit(main())
