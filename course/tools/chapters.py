"""Chapter list shared by the tools: the CHAPTERS literal in assets/course.js.

Run from the project root:  python3 course/tools/chapters.py
course.js builds the sidebar and the previous/next links from CHAPTERS, so it is
the one place the chapter list is written. Tools read it here instead of keeping
their own copies. The literal is read as data (double-quoted strings, bare keys,
true/false); anything else is an error. The same reader for Node is chapters.mjs,
and tests/chapters.test.mjs checks both against the value the browser sees.
The only tool that writes CHAPTERS is tools/restructure.py (a chapter renumbering):
it replaces strings in place at the offsets of tokens() and reads the result back
with parse().
"""
import json
import os
import re

COURSE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(COURSE, "assets", "course.js")
CHAPTER = re.compile(r"ch\d{2}-[a-z]+\.html")
PAGE = re.compile(r"[A-Za-z0-9][\w-]*\.html")
START = re.compile(r"\bvar CHAPTERS\s*=\s*")
TOKEN = re.compile(r'\s+|"(?:[^"\\\n]|\\.)*"|[\[\]{},:]|true\b|false\b|(?P<key>[A-Za-z_$][\w$]*)(?=\s*:)')


def tokens(text, source=SOURCE):
    """The tokens of the CHAPTERS literal in text, from its "[" to the matching "]" (re.Match, spaces included)."""
    start = START.search(text)
    if not start or not text.startswith("[", start.end()):
        raise ValueError("CHAPTERS array not found in " + source)
    pos, depth, out = start.end(), 0, []
    while True:
        token = TOKEN.match(text, pos)
        if not token:
            raise ValueError(f"unexpected text in CHAPTERS at offset {pos}")
        word, pos = token.group(), token.end()
        depth += (word in ("[", "{")) - (word in ("]", "}"))
        out.append(token)
        if depth == 0:
            return out


def parse(text, source=SOURCE):
    """The CHAPTERS value in the text of course.js: [{part, items: [[file, label, title]], collapsed?}]."""
    value = json.loads("".join(json.dumps(t.group()) if t.group("key") else t.group() for t in tokens(text, source)))
    files = []
    for group in value:
        if not (isinstance(group, dict) and set(group) <= {"part", "items", "collapsed"}
                and isinstance(group.get("part"), str) and isinstance(group.get("items"), list)
                and isinstance(group.get("collapsed", False), bool)):
            raise ValueError(f"malformed CHAPTERS group {group!r}")
        for item in group["items"]:
            if not (isinstance(item, list) and len(item) == 3 and all(isinstance(x, str) for x in item)
                    and PAGE.fullmatch(item[0])):
                raise ValueError(f"malformed CHAPTERS item {item!r}")
            files.append(item[0])
    if len(files) != len(set(files)):
        raise ValueError("duplicate page in CHAPTERS")
    return value


def groups(source=SOURCE):
    """The CHAPTERS value of course.js in sidebar order."""
    with open(source, encoding="utf-8") as f:
        return parse(f.read(), source)


def items(source=SOURCE, archived=False):
    """[file, label, title] of the current edition, or of the collapsed previous edition."""
    return [item for group in groups(source) if group.get("collapsed", False) == archived
            for item in group["items"]]


def pages(source=SOURCE, archived=False):
    return [item[0] for item in items(source, archived)]


def chapters(source=SOURCE):
    """Numbered chapter files (chNN-name.html) of the current edition, in order."""
    return [name for name in pages(source) if CHAPTER.fullmatch(name)]


if __name__ == "__main__":
    print(json.dumps(groups(), ensure_ascii=False, indent=1))
