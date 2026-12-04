"""Check managed files against the reviewed release manifest, offline."""

import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

MANIFEST = ".github/template-manifest.json"
OVERRIDES = "template-overrides.json"
META = {".copier-answers.yml", ".github/book.json", ".github/check_template_drift.py"}
CORRECTION = {
    "verso-translated": ".github/ISSUE_TEMPLATE/correction.md",
    "html-split": "tools/pages/correction.md",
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


def managed(profile):
    require(isinstance(profile, str) and profile in CORRECTION, "profile")
    return {
        ".github/CODEOWNERS",
        ".github/pull_request_template.md",
        CORRECTION[profile],
    }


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
    forms = managed(manifest["profile"])
    files = manifest["files"]
    require(isinstance(files, dict) and files.keys() == forms | META, "manifest paths")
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
