"""Reference integrity check for the course pages (stdlib only).

Run from the project root:  python3 course/tests/check_refs.py
Every "N장", "N.k절", "정의 N.i", "표 N.i", "부록 X" and book link must name a
numbered target that exists; numbers of other books must be recognised as external
(context rules or docs/renumber-exclusions.json). Exit code 1 on any failure.
The work is done by tools/refgraph.py; see docs/restructure.md.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import refgraph  # noqa: E402

if __name__ == "__main__":
    sys.exit(refgraph.main(["--check", "--root", ROOT]))
