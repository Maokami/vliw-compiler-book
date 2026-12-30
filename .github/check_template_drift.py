"""Check managed files against the reviewed release manifest, offline."""

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

MANIFEST = ".github/template-manifest.json"
BOOK = ".github/book.json"
WORKFLOWS = ".github/workflows"
# Public repositories block this trigger by default; privileged follow-ups use
# workflow_run, schedule or workflow_dispatch on default-branch code instead.
FORBIDDEN_TRIGGERS = {"pull_request_target"}
OVERRIDES = "template-overrides.json"
META = {".copier-answers.yml", ".github/book.json", ".github/check_template_drift.py"}
CORRECTION = {
    "verso-translated": ".github/ISSUE_TEMPLATE/correction.md",
    "html-split": "tools/pages/correction.md",
}


MANAGED_EXTRAS = {
    "verso-translated": {
        ".devcontainer/devcontainer.json",
        ".devcontainer/setup.sh",
        "verso/polish.py",
        "verso/lean_playground.py",
        "verso/lean_sources_ui.py",
        "verso/lean-playground.json",
        "verso/static/textbook-ui.css",
        "verso/static/lean-playground.css",
        "verso/static/lean-playground.js",
        "verso/static/workbook-drafts.mjs",
        "verso/static/workbook-views.mjs",
        "verso/static/workbook-views.css",
        "verso/static/workbook.html",
    },
    "static-pages": set(),
    "html-split": {
        "tools/pages/polish.py",
        "tools/pages/textbook-ui.css",
    },
}

READER_SUITE_VERSO = {
    "verso/static/ui-next.js",
    "verso/static/reader.js",
    "verso/static/term-popover.js",
    "verso/static/study.js",
    "verso/static/study-math.js",
    "verso/static/korean-search.js",
    "verso/term_popovers.py",
    "verso/ui_enhancements.py",
    "verso/diagram_ids.py",
}

READER_SUITE_HTML = {
    "tools/pages/ui-next.js",
    "tools/pages/reader.js",
    "tools/pages/term-popover.js",
    "tools/pages/study-math.js",
}

INTAKE_COMPOSER_VERSO = {
    "verso/static/composer.js",
    "verso/static/composer.css",
}

PDF_RELEASE_VERSO = {
    "verso/print_book.py",
    ".github/workflows/build-pdfs.yml",
}

CONTINUOUS_AI_VERSO = {
    ".github/workflows/pr-activity.yml",
    ".github/workflows/template-drift.yml",
    ".github/workflows/maintenance-dispatch.yml",
    ".github/workflows/translation-merge.yml",
    "scripts/pr_event.py",
    "scripts/merge_translation.py",
}


def require(condition, field):
    if not condition:
        raise ValueError(field)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate key")
        result[key] = value
    return result


def managed(
    profile,
    learner_project=False,
    *,
    lean_module="Book",
    reader_suite=False,
    feedback_mode="static-issue-links",
    pdf_release=False,
    continuous_ai=False,
):
    require(isinstance(profile, str) and profile in CORRECTION, "profile")
    files = {
        ".github/CODEOWNERS",
        ".github/pull_request_template.md",
        CORRECTION[profile],
    } | MANAGED_EXTRAS[profile]
    if profile == "verso-translated":
        if learner_project:
            files.add(".devcontainer/author/devcontainer.json")
        if reader_suite:
            files |= READER_SUITE_VERSO | {
                f"verso/{lean_module}/Disclosure.lean",
                f"verso/{lean_module}/Diagrams/Style.lean",
            }
        if feedback_mode == "intake-composer":
            files |= INTAKE_COMPOSER_VERSO
        if pdf_release:
            files |= PDF_RELEASE_VERSO
        if continuous_ai:
            files |= CONTINUOUS_AI_VERSO
    elif profile == "html-split" and reader_suite:
        files |= READER_SUITE_HTML
    return files


def regular(root, name):
    path = root
    for part in Path(name).parts:
        path = path / part
        require(not path.is_symlink(), "symlink: " + name)
    require(not path.exists() or path.is_file(), "file type: " + name)
    return path


def fingerprint(path):
    mode = "100755" if path.stat().st_mode & stat.S_IXUSR else "100644"
    return {"mode": mode, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def document(path, keys):
    value = json.loads(path.read_bytes(), object_pairs_hook=unique)
    require(isinstance(value, dict) and value.keys() == keys, "document fields")
    require(
        type(value["schema_version"]) is int and value["schema_version"] == 1,
        "schema_version",
    )
    return value


def digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def status(expected, actual, override):
    if actual is None:
        return "missing"
    if actual["mode"] != expected["mode"]:
        return "mode"
    if actual == expected:
        return "stale" if override else "clean"
    if override and (override["base_sha256"], override["local_sha256"]) == (
        expected["sha256"],
        actual["sha256"],
    ):
        return "override"
    return "drift"


ESCAPES = {
    "0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n", "v": "\v",
    "f": "\f", "r": "\r", "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\",
    "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029", "\n": "",
}
HEX = {"x": 2, "u": 4, "U": 8}


class Incomplete(ValueError):
    """A quoted scalar or flow collection continues on the next line."""


def quoted(text, i):
    """Decode the YAML quoted scalar starting at text[i]; return (value, end)."""
    quote, value, i = text[i], [], i + 1
    while i < len(text):
        char = text[i]
        if char == quote:
            if quote == "'" and text[i + 1 : i + 2] == "'":
                value.append("'")
                i += 2
                continue
            return "".join(value), i + 1
        if char == "\n":
            value.append(" ")  # A line break inside a quoted scalar folds to a space.
            i += 1
            continue
        if char == "\\" and quote == '"':
            code = text[i + 1 : i + 2]
            size = HEX.get(code, 0)
            digits = text[i + 2 : i + 2 + size]
            if len(digits) < size or not code:
                raise Incomplete("escape")
            require(code in ESCAPES or (len(digits) == size > 0 and all(
                c in "0123456789abcdefABCDEF" for c in digits)), "escape")
            value.append(chr(int(digits, 16)) if size else ESCAPES[code])
            i += 2 + size
            continue
        value.append(char)
        i += 1
    raise Incomplete("quoted scalar")


def starts(text, chars):
    return bool(text) and text[0] in chars


def plain(text):
    text = " ".join(text.split("\n")).strip()
    require(text and text[0] not in "&*!|>%@`[]{},#'\"" and text[:2] not in ("? ", "- "), "scalar")
    require(text not in ("?", "-"), "scalar")
    return text


def spaces(text, i):
    while i < len(text) and text[i] in " \n":
        i += 1
    return i


def flow_node(text, i):
    """Parse one flow node; return (value, end). Mapping keys are strings."""
    i = spaces(text, i)
    if i == len(text):
        raise Incomplete("flow")
    char = text[i]
    if char in "'\"":
        return quoted(text, i)
    if char not in "[{":
        start = i
        while i < len(text) and text[i] not in ",[]{}" and not (
            text[i] == ":" and text[i + 1 : i + 2] in ("", " ", ",", "[", "]", "{", "}")
        ):
            i += 1
        return plain(text[start:i]), i
    close = "]" if char == "[" else "}"
    items = [] if char == "[" else {}
    i += 1
    while True:
        i = spaces(text, i)
        if i == len(text):
            raise Incomplete("flow")
        if text[i] == close:
            return items, i + 1
        key, value = None, None
        if text[i] != ":":
            key, i = flow_node(text, i)
            i = spaces(text, i)
        if text[i : i + 1] == ":":
            require(isinstance(key, str), "flow key")
            i = spaces(text, i + 1)
            if i == len(text):
                raise Incomplete("flow")
            if text[i] not in "," + close:
                value, i = flow_node(text, i)
            entry = {key: value}
        else:
            require(key is not None, "flow")
            entry = key if isinstance(items, list) else {key: None}
        if isinstance(items, list):
            items.append(entry)
        else:
            require(isinstance(key, str) and key not in items, "flow key")
            items[key] = value
        i = spaces(text, i)
        if i == len(text):
            raise Incomplete("flow")
        require(text[i] in "," + close, "flow")
        i += text[i] == ","


def uncomment(line, quote=None):
    """Drop a trailing comment outside quoted scalars; return (text, open quote)."""
    i = 0
    while i < len(line):
        char = line[i]
        if quote:
            if char == "\\" and quote == '"':
                i += 1
            elif char == quote and quote == "'" and line[i + 1 : i + 2] == "'":
                i += 1
            elif char == quote:
                quote = None
        elif char in "'\"" and (i == 0 or line[i - 1] in " \t[{,:"):
            quote = char
        elif char == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip(), quote
        i += 1
    return line.rstrip(), quote


def bare(line):
    return uncomment(line)[0]


def depth(line):
    require(not line.startswith("\t"), "tab indentation")
    return len(line) - len(line.lstrip(" "))


def key_line(line):
    """Split a block mapping entry into its decoded key and the rest."""
    if starts(line, "'\""):
        key, end = quoted(line, 0)
        rest = line[end:].lstrip(" ")
        require(rest[:1] == ":", "mapping key")
        return key, rest[1:].strip()
    end = next((i for i, c in enumerate(line) if c == ":" and line[i + 1 : i + 2] in ("", " ")), None)
    require(end is not None, "mapping key")
    return plain(line[:end]), line[end + 1 :].strip()


def continued(text, lines, i, minimum):
    """Parse a flow or quoted value that may continue over following lines."""
    quote = uncomment(text)[1]
    while True:
        try:
            if starts(text, "'\""):
                value, end = quoted(text, 0)
                require(not text[end:].strip(), "quoted scalar")
                return value, i
            value, end = flow_node(text, 0)
            require(not text[end:].strip(), "flow")
            return value, i
        except Incomplete:
            require(i < len(lines), "unterminated value")
            line, quote = uncomment(lines[i], quote)
            require(not line.strip() or depth(line) >= minimum, "flow indentation")
            text += "\n" + line.strip()
            i += 1


def item(text, lines, i, minimum):
    if starts(text, "[{'\""):
        return continued(text, lines, i, minimum)
    try:
        return {key_line(text)[0]: None}, i
    except ValueError:
        return plain(text), i


def names(value):
    if isinstance(value, str):
        return [value]
    require(isinstance(value, (list, dict)) and value, "workflow triggers")
    found = []
    for entry in value:
        if isinstance(entry, dict):
            require(len(entry) == 1, "workflow triggers")
            entry = next(iter(entry))
        require(isinstance(entry, str), "workflow triggers")
        found.append(entry)
    return found


def entry_start(line):
    return line[:1] == "-" and line[1:2] in ("", " ")


def block(lines, i):
    """Read the indented (or indentless sequence) value below `on:`."""
    rows = []
    while i < len(lines):
        line = bare(lines[i])
        if line.strip():
            if depth(line) == 0 and not (entry_start(line) and (not rows or rows[0][1] == 0)):
                break
            rows.append((i, depth(line), line.strip()))
        i += 1
    require(rows, "workflow triggers")
    level = rows[0][1]
    if entry_start(rows[0][2]):
        events = []
        for row, at, text in rows:
            require(at == level and entry_start(text), "sequence")
            events.append(item(text[1:].strip(), [], 0, 0)[0])
        return events, i
    if starts(rows[0][2], "[{") or (starts(rows[0][2], "'\"") and len(rows) == 1 and ":" not in rows[0][2][1:]):
        text = " ".join(text for _, _, text in rows)
        return continued(text, [], 0, 0)[0], i
    events, skip, last = {}, 0, None
    for row, at, text in rows:
        if row < skip or at > level:
            continue
        require(at == level, "mapping indentation")
        if entry_start(text):
            # A block sequence may sit at its key's indentation.
            require(last is not None and events[last] is None, "mapping indentation")
            continue
        try:
            key, rest = key_line(text)
        except ValueError:
            require(len(rows) == 1, "mapping key")
            return plain(text), i
        require(key not in events, "duplicate key")
        events[key], last = (rest or None), key
        if starts(rest, "[{'\""):
            skip = continued(rest, lines, row + 1, 1)[1]
    return events, i


def triggers(text):
    """Return the event names under the top-level `on` key of a workflow."""
    lines = text.lstrip("\ufeff").splitlines()
    events, seen, i = None, False, 0
    while i < len(lines):
        line = bare(lines[i])
        i += 1
        if not line.strip() or line in ("---", "...") or line.startswith("%"):
            require(line != "---" or not seen, "multiple documents")
            continue
        if not seen and starts(line, "{"):
            # A whole workflow written as one flow mapping.
            workflow, i = continued(line.strip(), lines, i, 0)
            require(isinstance(workflow, dict) and "on" in workflow, "workflow triggers")
            events = names(workflow["on"])
            while i < len(lines):
                rest = bare(lines[i])
                require(not rest.strip() or rest == "...", "workflow structure")
                i += 1
            break
        seen = True
        require(depth(line) == 0, "workflow structure")
        key, rest = key_line(line)
        if key == "on":
            require(events is None, "duplicate on")
            if rest:
                value, i = item(rest, lines, i, 0)
                require(not isinstance(value, dict) or rest[:1] == "{", "workflow triggers")
            else:
                value, i = block(lines, i)
            events = names(value)
            continue
        if starts(rest, "[{"):
            i = continued(rest, lines, i, 0)[1]
        while i < len(lines):
            line = bare(lines[i])
            if line.strip() and depth(line) == 0 and not (not rest and entry_start(line)):
                break
            i += 1
    require(events, "workflow triggers")
    return events


def forbidden_triggers(root):
    folder = root
    for part in Path(WORKFLOWS).parts:
        folder = folder / part
        require(not folder.is_symlink(), "symlink: " + WORKFLOWS)
    if not folder.exists():
        return []
    require(folder.is_dir(), "file type: " + WORKFLOWS)
    found = []
    for path in sorted(folder.iterdir()):
        if path.suffix not in (".yml", ".yaml"):
            continue
        name = WORKFLOWS + "/" + path.name
        require(path.is_file() and not path.is_symlink(), "file type: " + name)
        try:
            text = path.read_bytes().decode("utf-8")
            events = triggers(text)
        except (UnicodeDecodeError, ValueError) as exc:
            raise ValueError("workflow triggers: " + name) from exc
        found += [(name, event) for event in events if event in FORBIDDEN_TRIGGERS]
    return found


def infer_pack_options(root, profile, files):
    lean_module = "Book"
    for name in files:
        m = re.fullmatch(r"verso/([A-Z][A-Za-z0-9_]*)/Disclosure\.lean", name)
        if m:
            lean_module = m.group(1)
            break
    learner = ".devcontainer/author/devcontainer.json" in files
    reader = bool(files & (READER_SUITE_VERSO | READER_SUITE_HTML)) or any(
        re.fullmatch(r"verso/[A-Z][A-Za-z0-9_]*/(?:Disclosure|Diagrams/Style)\.lean", n)
        for n in files
    )
    feedback = "intake-composer" if (files & INTAKE_COMPOSER_VERSO) else "static-issue-links"
    pdf = bool(files & PDF_RELEASE_VERSO)
    ai = bool(files & CONTINUOUS_AI_VERSO)

    book_path = regular(root, BOOK)
    if book_path.is_file():
        try:
            book = json.loads(book_path.read_bytes(), object_pairs_hook=unique)
        except Exception:
            book = None
        if isinstance(book, dict) and book.get("schema_version") == 1 and book.get("profile") == profile:
            if isinstance(book.get("lean_module"), str):
                lean_module = book["lean_module"]
            learner = bool(book.get("learner_project"))
            reader = bool(book.get("reader_suite"))
            feedback = book.get("feedback_mode", "static-issue-links")
            pdf = bool(book.get("pdf_release"))
            ai = bool(book.get("continuous_ai"))
    return dict(
        learner_project=learner,
        lean_module=lean_module,
        reader_suite=reader,
        feedback_mode=feedback,
        pdf_release=pdf,
        continuous_ai=ai,
    )


def check(root, strict):
    manifest = document(
        regular(root, MANIFEST),
        {"schema_version", "template_tag", "template_commit", "profile", "files"},
    )
    require(
        re.fullmatch("[0-9a-f]{40}", manifest["template_commit"]), "template_commit"
    )
    require(
        isinstance(manifest["template_tag"], str) and manifest["template_tag"].strip(),
        "template_tag",
    )
    files = manifest["files"]
    require(isinstance(files, dict), "manifest paths")
    opts = infer_pack_options(root, manifest["profile"], set(files))
    forms = managed(
        manifest["profile"],
        opts["learner_project"],
        lean_module=opts["lean_module"],
        reader_suite=opts["reader_suite"],
        feedback_mode=opts["feedback_mode"],
        pdf_release=opts["pdf_release"],
        continuous_ai=opts["continuous_ai"],
    )
    require(files.keys() == forms | META, "manifest paths")
    path = regular(root, OVERRIDES)
    entries = (
        document(path, {"schema_version", "entries"})["entries"]
        if path.exists()
        else {}
    )
    require(isinstance(entries, dict) and entries.keys() <= forms, "override paths")
    print(manifest["template_tag"], manifest["template_commit"])
    drift = False
    for name, expected in sorted(files.items()):
        require(
            isinstance(expected, dict)
            and expected.keys() == {"sha256", "mode"}
            and expected["mode"] == "100644"
            and digest(expected["sha256"]),
            "fingerprint",
        )
        override = entries.get(name)
        if name in entries:
            require(
                isinstance(override, dict)
                and override.keys() == {"base_sha256", "local_sha256", "reason"}
                and digest(override["base_sha256"])
                and digest(override["local_sha256"])
                and isinstance(override["reason"], str)
                and override["reason"].strip(),
                "override",
            )
        path = regular(root, name)
        state = status(expected, fingerprint(path) if path.exists() else None, override)
        print(state, name, override["reason"] if override else "")
        drift |= state not in {"clean", "override"}
    for name, event in forbidden_triggers(root):
        print("forbidden-trigger", name, event)
        drift = True
    return int(strict and drift)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    try:
        sys.exit(check(args.root, args.strict))
    except (ValueError, OSError, TypeError) as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
