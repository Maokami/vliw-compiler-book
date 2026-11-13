"""Check external links used by the book (network required).

Run from the vliw-lab root:  python3 course/tools/check_links.py [--refs-only]
Collects URLs from assets/refs.js (url and doi) and from book pages (href="http…"),
requests each with HEAD then GET, and prints status. Publisher sites that block bots
(ACM DL, IEEE Xplore, MDPI) often answer 403; those are listed as 'blocked', not
'broken', and should be checked by hand or via Crossref.
"""
import os
import re
import sys
import urllib.error
import urllib.request

COURSE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = re.compile(r"^(index|references|cheatsheet|ch\d\d-[\w-]+|ap[A-Z]-[\w-]+|14-lab)\.html$")
UA = "Mozilla/5.0 (link checker for a local course)"


def urls():
    found = {}
    refs = open(os.path.join(COURSE, "assets", "refs.js"), encoding="utf-8").read()
    for key, body in re.findall(r'"([\w.-]+)":\s*\{(.*?)\}\s*,?\s*(?=\n\s*"|\n\s*/\*|\n\s*\};)', refs, re.S):
        for u in re.findall(r'url:\s*"(https?://[^"]+)"', body):
            found.setdefault(u, set()).add("refs:" + key)
        for d in re.findall(r'doi:\s*"([^"]+)"', body):
            found.setdefault("https://doi.org/" + d, set()).add("refs:" + key)
    if "--refs-only" not in sys.argv:
        for fn in sorted(os.listdir(COURSE)):
            if PAGES.match(fn):
                s = open(os.path.join(COURSE, fn), encoding="utf-8").read()
                for u in re.findall(r'href="(https?://[^"#]+)', s):
                    found.setdefault(u, set()).add(fn)
    return found


def status(url):
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status
        except urllib.error.HTTPError as e:
            if method == "GET" or e.code not in (403, 405, 400):
                return e.code
        except Exception as e:  # network error, TLS, timeout
            if method == "GET":
                return type(e).__name__
    return "?"


def main():
    bad = 0
    for url, where in sorted(urls().items()):
        st = status(url)
        tag = "ok" if st in (200, 301, 302) else ("blocked" if st in (401, 403, 202, 418, 429) else "BROKEN")
        bad += tag == "BROKEN"
        print(f"{tag:8} {st!s:>5}  {url}  <- {', '.join(sorted(where))[:120]}")
    print(f"broken: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
