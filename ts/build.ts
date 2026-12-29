// Deterministic TypeScript -> JS/MJS compiler & byte-for-byte --check verifier for vliw-compiler-book.
// Runs directly via `node ts/build.ts` or `node ts/build.ts --check`.
import { transform } from 'esbuild';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

interface BuildTarget {
  src: string;
  out: string;
  kind?: 'course' | 'refs' | 'cite-index' | 'w-reservation' | 'esm' | 'script';
}

const TARGETS: ReadonlyArray<BuildTarget> = [
  // Canonical course browser assets (classic <script> files)
  { src: 'ts/course/assets/refs.ts', out: 'course/assets/refs.js', kind: 'refs' },
  { src: 'ts/course/assets/cite-index.ts', out: 'course/assets/cite-index.js', kind: 'cite-index' },
  { src: 'ts/course/assets/course.ts', out: 'course/assets/course.js', kind: 'course' },
  { src: 'ts/course/assets/engine-core.ts', out: 'course/assets/engine-core.js', kind: 'script' },
  { src: 'ts/course/assets/engine-accel.ts', out: 'course/assets/engine-accel.js', kind: 'script' },
  { src: 'ts/course/assets/w-core.ts', out: 'course/assets/w-core.js', kind: 'script' },
  { src: 'ts/course/assets/w-accel.ts', out: 'course/assets/w-accel.js', kind: 'script' },
  { src: 'ts/course/assets/w-reservation.ts', out: 'course/assets/w-reservation.js', kind: 'w-reservation' },

  // Shared chapter parser module
  { src: 'ts/course/tools/chapters.ts', out: 'course/tools/chapters.mjs', kind: 'esm' },

  // Public GitHub Pages reader scripts
  { src: 'ts/tools/pages/reader.ts', out: 'tools/pages/reader.js', kind: 'script' },
  { src: 'ts/tools/pages/intake.ts', out: 'tools/pages/intake.js', kind: 'script' },
  { src: 'ts/tools/pages/ui-next.ts', out: 'tools/pages/ui-next.js', kind: 'script' },

  // Cloudflare Worker for public reader feedback intake
  { src: 'ts/reader-intake/worker.ts', out: 'reader-intake/worker.mjs', kind: 'esm' },

  // Collaboration Worker & D1/R2 runtime modules
  { src: 'ts/app/anchors.ts', out: 'app/anchors.js', kind: 'esm' },
  { src: 'ts/app/client.ts', out: 'app/client.js', kind: 'esm' },
  { src: 'ts/app/content-history.ts', out: 'app/content-history.js', kind: 'esm' },
  { src: 'ts/app/content.ts', out: 'app/content.js', kind: 'esm' },
  { src: 'ts/app/github-auth.ts', out: 'app/github-auth.js', kind: 'esm' },
  { src: 'ts/app/history-client.ts', out: 'app/history-client.js', kind: 'esm' },
  { src: 'ts/app/history-diff.ts', out: 'app/history-diff.js', kind: 'esm' },
  { src: 'ts/app/note-view.ts', out: 'app/note-view.js', kind: 'esm' },
  { src: 'ts/app/page-aliases.ts', out: 'app/page-aliases.js', kind: 'esm' },
  { src: 'ts/app/session.ts', out: 'app/session.js', kind: 'esm' },
  { src: 'ts/app/worker.ts', out: 'app/worker.js', kind: 'esm' },

  // Node build, migration, rendering & publishing tools
  { src: 'ts/tools/build.ts', out: 'tools/build.mjs', kind: 'esm' },
  { src: 'ts/tools/cloud_render.ts', out: 'tools/cloud_render.mjs', kind: 'esm' },
  { src: 'ts/tools/continuous_render.ts', out: 'tools/continuous_render.mjs', kind: 'esm' },
  { src: 'ts/tools/dev.ts', out: 'tools/dev.mjs', kind: 'esm' },
  { src: 'ts/tools/local_migrations.ts', out: 'tools/local_migrations.mjs', kind: 'esm' },
  { src: 'ts/tools/publish_content.ts', out: 'tools/publish_content.mjs', kind: 'esm' },
];

const OUT_BY_SRC = new Map<string, string>(
  TARGETS.map(t => [path.resolve(ROOT, t.src), path.resolve(ROOT, t.out)])
);

function rewriteEsmImports(code: string, target: BuildTarget): string {
  const srcDir = path.dirname(path.resolve(ROOT, target.src));
  const outDir = path.dirname(path.resolve(ROOT, target.out));
  return code.replace(
    /((?:from|import)\s+['"])(\.[^'"]+)(['"])/g,
    (_full, prefix: string, spec: string, suffix: string) => {
      const resolvedSrc = path.resolve(srcDir, spec);
      const mappedOut = OUT_BY_SRC.get(resolvedSrc);
      const destPath = mappedOut || resolvedSrc;
      let rel = path.relative(outDir, destPath).split(path.sep).join('/');
      if (!rel.startsWith('.')) rel = './' + rel;
      return prefix + rel + suffix;
    }
  );
}

function extractChaptersLiteral(tsSource: string): string {
  const start = tsSource.indexOf('  var CHAPTERS');
  const endMarker = '\n  ];';
  const end = tsSource.indexOf(endMarker, start);
  if (start < 0 || end < 0) throw new Error('Could not locate CHAPTERS literal in course.ts');
  const raw = tsSource.slice(start, end + endMarker.length);
  return raw.replace('var CHAPTERS: VLChapterGroup[] =', 'var CHAPTERS =');
}

function postProcessCourseJs(code: string, tsSource: string): string {
  // 1. Preserve exact CHAPTERS data literal format parsed by course/tools/chapters.py & chapters.mjs & tools/restructure.py
  const literal = extractChaptersLiteral(tsSource);
  const replaced = code.replace(/^\s*var CHAPTERS\s*=\s*\[[\s\S]*?\n\s*\];/m, literal);
  if (!replaced.includes(literal)) throw new Error('Failed to inject canonical CHAPTERS literal in course.js');

  // 2. Preserve exact hook lines expected by tools/export_artifact.py
  let out = replaced;
  out = out.replace(
    /^\s*function currentFile\(\)\s*\{[\s\S]*?^\s*\}/m,
    '  function currentFile() {\n    var p = decodeURIComponent(location.pathname.split("/").pop() || "index.html");\n    return /\\.html$/.test(p) ? p : p + ".html";\n  }'
  );
  out = out.replace(/^\s*function scrollSpy\(\)\s*\{/m, '  function scrollSpy() {');
  out = out.replace(
    /^\s*window\.addEventListener\("scroll",\s*function\s*\(\)\s*\{[\s\S]*?requestAnimationFrame\(update\);[\s\S]*?\},\s*\{\s*passive:\s*true\s*\}\);/m,
    '    window.addEventListener("scroll", function () { if (!pending) { pending = true; requestAnimationFrame(update); } }, { passive: true });'
  );
  out = out.replace(
    /^\s*document\.addEventListener\("keydown",\s*function\s*\(e\)\s*\{[\s\S]*?hidePop\(\);\s*closeNav\(\);[\s\S]*?\}\);/m,
    '    document.addEventListener("keydown", function (e) { if (e.key === "Escape") { hidePop(); closeNav(); } });'
  );
  out = out.replace(
    /^\s*document\.addEventListener\("DOMContentLoaded",\s*function\s*\(\)\s*\{/m,
    '  document.addEventListener("DOMContentLoaded", function () {'
  );
  out = out.replace(/^\s*VL\.mountAll\(\);/m, '    VL.mountAll();');
  out = out.replace(/\n\s*\}\);\n\}\)\(\);\s*$/, '\n  });\n})();\n');
  return out;
}

function postProcessRefsJs(code: string): string {
  // course/tests/check_pages.py bib_keys() parses ^\s*"([\w.-]+)":\s*\{ — ensure all top-level bib keys stay double-quoted!
  const start = code.indexOf('var R = {');
  if (start < 0) throw new Error('var R = { not found in refs.js');
  const head = code.slice(0, start);
  const body = code.slice(start).replace(/^(\s*)([A-Za-z_$][\w$]*):\s*\{/gm, '$1"$2": {');
  return head + body;
}

function postProcessCiteIndexJs(tsSource: string): string {
  // Emit exact same deterministic single-line-wrapped JSON format as course/tools/build_index.py
  const marker = 'root.VL.CITE_INDEX = ';
  const idx = tsSource.indexOf(marker);
  const endIdx = tsSource.lastIndexOf(';\n})(');
  if (idx < 0 || endIdx < 0) throw new Error('Malformed cite-index.ts');
  const jsonPayload = tsSource.slice(idx + marker.length, endIdx);
  return (
    '/* generated by course/tools/build_index.py — do not edit */\n' +
    '(function (root) { root.VL = root.VL || {}; root.VL.CITE_INDEX = ' +
    jsonPayload +
    "; })(typeof window !== 'undefined' ? window : this);\n"
  );
}

function postProcessReservationJs(code: string): string {
  // Preserve exact hook lines expected by tools/export_artifact.py
  let out = code;
  out = out.replace(
    /document\.querySelectorAll\("\[data-reservation-demo\]"\)\.forEach\(mount\);/,
    'document.querySelectorAll("[data-reservation-demo]").forEach(mount);'
  );
  out = out.replace(/^\s*if \(document\.readyState === "loading"\)/m, '  if (document.readyState === "loading")');
  return out;
}

async function compileTarget(target: BuildTarget): Promise<string> {
  const srcPath = path.resolve(ROOT, target.src);
  const tsSource = await readFile(srcPath, 'utf8');
  if (target.kind === 'cite-index') {
    return postProcessCiteIndexJs(tsSource);
  }
  const result = await transform(tsSource, {
    loader: 'ts',
    target: 'es2022',
    supported: { 'import-attributes': true },
    charset: 'utf8',
    legalComments: 'inline',
  });
  let code = result.code;
  if (target.kind === 'esm') {
    code = rewriteEsmImports(code, target);
  } else if (target.kind === 'course') {
    code = postProcessCourseJs(code, tsSource);
  } else if (target.kind === 'refs') {
    code = postProcessRefsJs(code);
  } else if (target.kind === 'w-reservation') {
    code = postProcessReservationJs(code);
  }
  if (!code.endsWith('\n')) code += '\n';
  return code;
}

const checkOnly = process.argv.includes('--check');
const mismatches: string[] = [];

for (const target of TARGETS) {
  const expected = await compileTarget(target);
  const outPath = path.resolve(ROOT, target.out);
  if (checkOnly) {
    if (!existsSync(outPath)) {
      mismatches.push(`${target.out} (missing)`);
      continue;
    }
    const actual = await readFile(outPath, 'utf8');
    if (actual !== expected) mismatches.push(target.out);
  } else {
    await mkdir(path.dirname(outPath), { recursive: true });
    await writeFile(outPath, expected, 'utf8');
  }
}

if (checkOnly) {
  if (mismatches.length > 0) {
    console.error('TypeScript build drift detected in:\n  ' + mismatches.join('\n  '));
    process.exit(1);
  }
  console.log(`TS check OK: ${TARGETS.length} compiled JS/MJS targets match TypeScript sources byte-for-byte.`);
} else {
  console.log(`Compiled ${TARGETS.length} TypeScript sources into JS/MJS targets.`);
}
