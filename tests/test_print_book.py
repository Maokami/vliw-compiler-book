import json
import os
import shutil
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from print_book import (  # noqa: E402
    EXTRACT,
    PUBLIC_SITE,
    VOLUMES,
    Article,
    Source,
    load_article,
    print_link,
    publication_groups,
    serve,
    volume_filename,
)


class VolumeStructureTest(unittest.TestCase):
    def test_all_seven_volumes_and_smoke_chapters(self):
        expected_parts = {
            "part1": ["ch01-ilp", "ch02-machine", "ch03-contract"],
            "part2": ["ch04-deps", "ch05-list", "ch06-modulo", "ch07-registers"],
            "part3": ["ch08-regions", "ch09-loops", "ch10-clusters", "ch11-isa"],
            "part4": ["ch12-tiles", "ch13-async"],
            "part5": ["ch14-trust", "ch15-sota"],
            "appendix": ["apA-walkthrough", "apB-hexagon", "cheatsheet", "glossary"],
        }
        for vol, keys in expected_parts.items():
            with self.subTest(volume=vol):
                [(_, sources)] = publication_groups(vol)
                self.assertEqual([s.key for s in sources], keys)
                self.assertEqual(volume_filename(vol), f"vliw-{vol}-ko.pdf")

        full_keys = [s.key for _, sources in publication_groups("full") for s in sources]
        self.assertEqual(
            full_keys,
            expected_parts["part1"]
            + expected_parts["part2"]
            + expected_parts["part3"]
            + expected_parts["part4"]
            + expected_parts["part5"]
            + expected_parts["appendix"]
            + ["references"],
        )
        self.assertEqual(volume_filename("full"), "vliw-book-ko.pdf")

        for ch_num in range(1, 16):
            [(_, [source])] = publication_groups("full", smoke=ch_num)
            self.assertTrue(source.key.startswith(f"ch{ch_num:02d}-"))
            self.assertEqual(volume_filename("full", smoke=ch_num), f"vliw-chapter-{ch_num:02d}-ko.pdf")


class PrintLinkResolutionTest(unittest.TestCase):
    def test_internal_and_external_links_resolve_cleanly(self):
        ch02 = Article(Source("/course/ch02-machine.html", "ch02-machine"), "2장", "", {"latency": "print-ch02-id-1"}, [], [], [])
        glossary = Article(Source("/course/glossary.html", "glossary"), "용어집", "", {"term-issue": "print-gl-id-4"}, [], [], [])
        articles = {a.source.path: a for a in (ch02, glossary)}
        base = "http://127.0.0.1:19876"

        cases = {
            "/course/ch02-machine.html": "#print-ch02-machine",
            "/course/ch02-machine.html#latency": "#print-ch02-id-1",
            "/course/glossary.html#term-issue": "#print-gl-id-4",
            "/course/ch02-machine.html#missing": PUBLIC_SITE + "/course/ch02-machine.html#missing",
            "/course/ch06-modulo.html#bounds": PUBLIC_SITE + "/course/ch06-modulo.html#bounds",
            "/course/ch02-machine.html?mode=1#latency": PUBLIC_SITE + "/course/ch02-machine.html?mode=1#latency",
        }
        for rel, expected in cases.items():
            with self.subTest(rel=rel):
                self.assertEqual(print_link(base + rel, base, articles), expected)

        self.assertEqual(
            print_link(PUBLIC_SITE + "/course/ch02-machine.html#latency", base, articles),
            "#print-ch02-id-1",
        )
        self.assertEqual(
            print_link("https://example.org/spec.pdf", base, articles),
            "https://example.org/spec.pdf",
        )


class MultiFramePrintExtractionTest(unittest.TestCase):
    def test_extract_unhides_all_step_frames_and_renders_step_captions(self):
        chrome_bin = os.environ.get("CHROME_BIN") or ("/tmp/chromium" if Path("/tmp/chromium").is_file() else "")
        site = ROOT / "build" / "pages"
        if not (site / "course" / "ch06-modulo.html").is_file():
            subprocess.run([sys.executable, "tools/build_pages.py"], cwd=ROOT, check=True)
        script = f"""
import assert from 'node:assert/strict';
import http from 'node:http';
import {{ readFile }} from 'node:fs/promises';
import path from 'node:path';
import {{ chromium }} from 'playwright';

const siteDir = {json.dumps(str(site))};
const extractFn = {EXTRACT};
const MIME = {{ '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'application/javascript', '.json': 'application/json', '.svg': 'image/svg+xml' }};
const server = http.createServer(async (req, res) => {{
  const p = path.join(siteDir, decodeURIComponent((req.url || '/').split('?')[0]));
  try {{ const buf = await readFile(p); res.writeHead(200, {{ 'content-type': MIME[path.extname(p)] || 'application/octet-stream' }}); res.end(buf); }}
  catch {{ res.writeHead(404); res.end('Not Found'); }}
}});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${{server.address().port}}`;
let browser;
try {{
  browser = await chromium.launch({{ headless: true, ...({json.dumps(chrome_bin)} ? {{ executablePath: {json.dumps(chrome_bin)} }} : {{}}) }});
}} catch (err) {{
  server.close();
  if (String(err).includes("Executable doesn't exist")) process.exit(77);
  throw err;
}}
try {{
  const page = await browser.newPage({{ viewport: {{ width: 800, height: 1100 }} }});
  await page.route('**/*', route => route.request().url().startsWith(base + '/') ? route.continue() : route.abort());
  await page.goto(base + '/course/ch06-modulo.html', {{ waitUntil: 'load' }});
  const result = await page.evaluate(extractFn, {{ key: 'ch06-modulo', label: '6장', cover: false }});
  assert.ok(!result.markup.includes('style="display: none'), 'frames must not retain inline display:none');
  assert.ok(!result.markup.includes('class="frame-caption"'), 'interactive single-frame caption must be removed');
  const count = (result.markup.match(/class="print-frame-caption"/g) || []).length;
  assert.equal(count, 7, `expected 7 print-frame-caption blocks in ch06 Fig 6.1, got ${{count}}`);
  for (const s of ['1 / 7', '2 / 7', '3 / 7', '4 / 7', '5 / 7', '6 / 7', '7 / 7', 'cycle 0 (prologue)', 'cycle 6 (kernel)', 'cycle 13 (epilogue의 끝)']) {{
    assert.ok(result.markup.includes(s), `missing ${{s}}`);
  }}
}} finally {{
  await browser.close();
  server.close();
}}
"""
        res = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True)
        if res.returncode == 77:
            self.skipTest("Playwright browser binary not installed")
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "requires jq and Bash")
class RollingPdfReleaseWorkflowTest(unittest.TestCase):
    def test_manifest_is_published_only_after_all_seven_remote_pdfs_match(self):
        workflow = ROOT / ".github/workflows/build-pdfs.yml"
        step = workflow.read_text(encoding="utf-8").split("      - name: Update the rolling PDF release\n", 1)[1]
        shell = dedent(step.split("        run: |\n", 1)[1])

        for scenario in ("retry", "first", "pdf-size", "pdf-digest", "manifest-digest"):
            with self.subTest(scenario=scenario), TemporaryDirectory() as folder:
                tmp = Path(folder)
                artifacts = tmp / "pdf-release"
                artifacts.mkdir()
                files = {}
                for vol in VOLUMES:
                    name = volume_filename(vol)
                    data = f"PDF-{vol}".encode()
                    (artifacts / name).write_bytes(data)
                    files[name] = {"pages": 12, "bytes": len(data), "sha256": sha256(data).hexdigest()}
                (artifacts / "manifest.json").write_text(
                    json.dumps({"source_commit": "fixture", "files": files}),
                    encoding="utf-8",
                )
                (tmp / "gh").write_text(
                    f"#!{sys.executable}\n"
                    + dedent(r"""
                        import hashlib
                        import json
                        import os
                        import sys
                        from pathlib import Path

                        scenario = os.environ["SCENARIO"]
                        args = sys.argv[1:]
                        state_file = Path("state.json")
                        existing = state_file.exists()
                        state = json.loads(state_file.read_text()) if existing else {
                            "assets": [{"name": "manifest.json", "digest": "sha256:old", "size": 3}],
                            "isDraft": False,
                        }
                        with Path("calls").open("a") as calls:
                            print(" ".join(args), file=calls)
                        if args[:2] == ["release", "view"]:
                            if scenario == "first" and not existing:
                                sys.exit(1)
                            print(json.dumps(state))
                        elif args[:2] == ["release", "create"]:
                            state = {"assets": [], "isDraft": True}
                        elif args[:2] == ["release", "delete-asset"]:
                            state["assets"] = [a for a in state["assets"] if a["name"] != args[3]]
                        elif args[:2] == ["release", "upload"]:
                            asset = Path(args[3])
                            if scenario == "retry" and asset.name == "vliw-book-ko.pdf" and not Path("failed").exists():
                                Path("failed").touch()
                                sys.exit(1)
                            data = asset.read_bytes()
                            digest = "sha256:" + hashlib.sha256(data).hexdigest()
                            if (scenario == "pdf-digest" and asset.name == "vliw-part5-ko.pdf"
                                    or scenario == "manifest-digest" and asset.name == "manifest.json"):
                                digest = "sha256:wrong"
                            size = len(data) + (scenario == "pdf-size" and asset.name == "vliw-part5-ko.pdf")
                            state["assets"] = [a for a in state["assets"] if a["name"] != asset.name]
                            state["assets"].append({"name": asset.name, "size": size, "digest": digest})
                        elif args[:2] == ["release", "edit"] or args[0] == "api":
                            state["isDraft"] = False
                        else:
                            sys.exit(2)
                        state_file.write_text(json.dumps(state))
                    """).lstrip(),
                    encoding="utf-8",
                )
                (tmp / "sleep").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                for executable in ("gh", "sleep"):
                    (tmp / executable).chmod(0o755)
                env = dict(
                    os.environ,
                    PATH=f"{tmp}:{os.environ['PATH']}",
                    SCENARIO=scenario,
                    SOURCE_COMMIT="fixture",
                    GITHUB_REPOSITORY="Maokami/vliw-compiler-book",
                )
                result = subprocess.run(
                    ["bash", "-e", "-o", "pipefail", "-c", shell],
                    check=False,
                    cwd=tmp,
                    env=env,
                    capture_output=True,
                    text=True,
                )
                calls = (tmp / "calls").read_text(encoding="utf-8").splitlines()
                uploads = [line.split()[3] for line in calls if line.startswith("release upload")]
                manifest = "pdf-release/manifest.json"
                state = json.loads((tmp / "state.json").read_text(encoding="utf-8"))
                has_manifest = any(a["name"] == "manifest.json" for a in state["assets"])
                if scenario in ("first", "retry"):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(set(uploads[:-1]), {f"pdf-release/{name}" for name in files})
                    self.assertEqual(uploads[-1], manifest)
                    self.assertTrue(has_manifest)
                    if scenario == "retry":
                        self.assertEqual(uploads.count("pdf-release/vliw-book-ko.pdf"), 2)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(has_manifest)
                    self.assertFalse(any(line.startswith(("api", "release edit")) for line in calls))
                    self.assertEqual(manifest in uploads, scenario == "manifest-digest")


def verify_smoke(folder=None):
    from pypdf import PdfReader

    folder = Path(folder or Path(os.environ["RUNNER_TEMP"]) / "pdf-smoke")
    reader = PdfReader(folder / "vliw-chapter-02-ko.pdf")
    text = " ".join(" ".join(page.extract_text().split()) for page in reader.pages)
    assert len(reader.pages) > 2 and "기계 모델" in text
    assert "\ufffd" not in text
    assert len(reader.outline[1][1]) >= 2
    print(f"Ch02 ko: {len(reader.pages)} pages; title and section bookmarks verified")


def verify_release(folder=None, source_commit=None):
    from pypdf import PdfReader

    folder = Path(folder or Path(os.environ["RUNNER_TEMP"]) / "pdf-release")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_commit"] == (source_commit or os.environ["GITHUB_SHA"])
    expected = {volume_filename(vol) for vol in VOLUMES}
    assert set(manifest["files"]) == expected
    for name, metadata in manifest["files"].items():
        path = folder / name
        assert path.stat().st_size == metadata["bytes"], name
        assert sha256(path.read_bytes()).hexdigest() == metadata["sha256"], name
        reader = PdfReader(path)
        assert len(reader.pages) == metadata["pages"] and reader.outline, name


if __name__ == "__main__":
    unittest.main()
