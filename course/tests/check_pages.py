"""Structural checks for the course HTML pages (stdlib only).

Run from the project root:  python3 course/tests/check_pages.py
Checks: tag balance, required chrome (sidebar, scripts), h2 ids, local links
and anchors, widget names against the registry, external script/CSS bans.
Exit code 1 on any failure. This is a structure check, not a visual review.
"""
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr", "path", "rect", "line", "circle", "polyline",
        "polygon", "use", "stop"}
CHAPTER_FILES = ["index.html",
                 "ch01-ilp.html", "ch02-machine.html", "ch03-contract.html", "ch04-deps.html",
                 "ch05-list.html", "ch06-modulo.html", "ch07-registers.html", "ch08-tiles.html",
                 "ch09-async.html", "ch10-trust.html", "ch11-sota.html",
                 "apB-walkthrough.html", "apC-regions.html", "glossary.html", "references.html", "cheatsheet.html",
                 "01-why-vliw.html", "02-contract.html", "03-dependences.html",
                 "04-list-scheduling.html", "05-modulo.html", "06-registers.html", "07-regions.html",
                 "08-tiles.html", "09-async.html", "10-search.html", "11-validation.html",
                 "12-implementations.html", "13-research.html"]
SCRIPTS = ["assets/refs.js", "assets/cite-index.js", "assets/course.js", "assets/engine-core.js", "assets/engine-accel.js",
           "assets/w-core.js", "assets/w-accel.js"]


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.errors = [], []
        self.ids, self.links, self.widgets, self.scripts, self.styles = set(), [], [], [], []
        self.h2 = []
        self.cites, self.has_bib, self.empty_src = [], False, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            if a["id"] in self.ids:
                self.errors.append(f"duplicate id {a['id']!r} (line {self.getpos()[0]})")
            self.ids.add(a["id"])
        if tag == "a" and a.get("href"):
            self.links.append((a["href"], self.getpos()[0]))
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])
        if tag == "link" and a.get("rel") == "stylesheet":
            self.styles.append(a.get("href", ""))
        if a.get("data-widget"):
            self.widgets.append((a["data-widget"], self.getpos()[0]))
        if tag == "h2":
            self.h2.append(a.get("id"))
        if tag == "cite" and a.get("data-ref"):
            self.cites += [(k, self.getpos()[0]) for k in re.split(r"[\s,]+", a["data-ref"]) if k]
        if "bibliography" in (a.get("class") or "").split():
            self.has_bib = True
        if tag == "pre" and "src" in (a.get("class") or "").split():
            self._src_line = self.getpos()[0]; self._src_text = ""
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_data(self, data):
        if getattr(self, "_src_line", None) is not None:
            self._src_text += data

    def handle_endtag(self, tag):
        if tag == "pre" and getattr(self, "_src_line", None) is not None:
            if not self._src_text.strip():
                self.empty_src.append(self._src_line)
            self._src_line = None
        if tag in VOID:
            return
        if not self.stack:
            self.errors.append(f"stray </{tag}> line {self.getpos()[0]}")
            return
        if self.stack[-1][0] == tag:
            self.stack.pop()
            return
        # tolerate implicitly closed <p>/<li>/<td>/<tr>/<dt>/<dd> like browsers do
        names = [t for t, _ in self.stack]
        if tag in names:
            while self.stack and self.stack[-1][0] != tag:
                t, line = self.stack.pop()
                if t not in ("p", "li", "td", "th", "tr", "dt", "dd", "option", "thead", "tbody"):
                    self.errors.append(f"<{t}> opened line {line} closed implicitly by </{tag}> line {self.getpos()[0]}")
            self.stack.pop()
        else:
            self.errors.append(f"stray </{tag}> line {self.getpos()[0]}")


def bib_keys():
    p = os.path.join(ROOT, "assets", "refs.js")
    if not os.path.exists(p):
        return set()
    return set(re.findall(r'^\s*"([\w.-]+)":\s*\{', open(p, encoding="utf-8").read(), re.M))


def registered_widgets():
    names = set()
    for f in ("assets/w-core.js", "assets/w-accel.js"):
        p = os.path.join(ROOT, f)
        if os.path.exists(p):
            names |= set(re.findall(r"VL\.register\(\s*[\"']([\w-]+)[\"']", open(p, encoding="utf-8").read()))
    return names


def main():
    failures = 0
    retired = 0
    pages = {}
    widgets_known = registered_widgets()
    keys_known = bib_keys()
    for name in CHAPTER_FILES:
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            print(f"MISSING {name}")
            failures += 1
            continue
        p = Page()
        p.feed(open(path, encoding="utf-8").read())
        p.close()
        pages[name] = p
    for name, p in pages.items():
        errs = list(p.errors)
        errs += [f"unclosed <{t}> from line {l}" for t, l in p.stack if t not in ("p", "li", "html", "body", "head")]
        for s in SCRIPTS:
            if s not in p.scripts:
                errs.append(f"missing script {s}")
        errs += [f"external script {s}" for s in p.scripts if re.match(r"https?:", s)]
        errs += [f"external stylesheet {s}" for s in p.styles if re.match(r"https?:", s)]
        errs += [f"h2 without id" for i in p.h2 if not i]
        errs += [f"unknown citation key {k!r} line {l}" for k, l in p.cites if k not in keys_known]
        if p.cites and not p.has_bib:
            errs.append("page cites sources but has no .bibliography placeholder")
        errs += [f"empty <pre class=src> line {l}" for l in p.empty_src]
        for w, line in p.widgets:
            if widgets_known and w not in widgets_known:
                errs.append(f"unknown widget {w!r} line {line}")
        for href, line in p.links:
            if re.match(r"(https?:|mailto:)", href):
                continue
            target, _, frag = href.partition("#")
            if target == "":
                if frag and frag not in p.ids:
                    errs.append(f"broken anchor #{frag} line {line}")
                continue
            full = os.path.normpath(os.path.join(ROOT, target))
            if not os.path.exists(full):
                # Archived chapters remain byte-for-byte unchanged. Only their
                # explicitly retired downloads/appendices are informational;
                # every missing link in the current edition is still an error.
                legacy = re.match(r"^\d{2}-", name)
                download = re.match(r"^\.\./(?:vliw_lab|tests|exercises|examples|tools|docs)/", target)
                appendix = target in ("14-lab.html", "apD-code.html")
                if legacy and (download or appendix):
                    print(f"ARCHIVE {name}:{line}: retired link {href}")
                    retired += 1
                else:
                    errs.append(f"broken link {href} line {line}")
            elif frag and target in pages and frag not in pages[target].ids:
                errs.append(f"broken anchor {href} line {line}")
        status = "OK  " if not errs else "FAIL"
        print(f"{status} {name}: h2={len(p.h2)} widgets={[w for w, _ in p.widgets]}")
        for e in errs[:25]:
            print("     -", e)
        failures += bool(errs)
    print(f"registered widgets: {sorted(widgets_known) or 'none yet'}; bibliography keys: {len(keys_known)}")
    print(f"pages checked: {len(pages)}, failing: {failures}; archived retired links: {retired}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
