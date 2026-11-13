"""Generate course/apD-code.html: the toy package's full source as a book appendix.

Run from the vliw-lab root:  python3 course/tools/build_code_appendix.py

Everything on the page except the Korean prose in this file is derived from
vliw_lab/*.py and the chapters: the import graph, line counts, the list of
definitions, which chapter quotes which definition (from the chapters'
<pre class="src" data-src> blocks) and the highlighted listings themselves.
Rerun it, then embed_code.py, whenever the package changes.
"""
import ast
import html
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from embed_code import APPENDIX, COURSE, PROJECT, anchor_id, definitions, highlight, read

PACKAGE = "vliw_lab"
# Reading order, the section title and one sentence on what the module is for.
MODULES = [
    ("model", "기계 모델과 의존성",
     "지연·점유·발행 폭으로 된 기계 계약, 직선 코드 IR, 예약표, 의존성 edge를 정의한다. 다른 모든 모듈이 여기에 기댄다."),
    ("schedule", "list scheduling과 검사기",
     "위상 순서와 높이, 자원 적합성 검사, cycle 단위 list scheduling, 그리고 스케줄러를 믿지 않고 점유를 다시 계산하는 검사기다."),
    ("simulate", "u32 실행과 차분 검사",
     "순차 기준 실행과, 완료를 먼저 반영한 뒤 발행하는 시간 실행을 비교해 스케줄이 값을 바꾸지 않는지 확인한다."),
    ("registers", "값의 수명과 레지스터 할당",
     "보수적인 수명 구간, 최대 겹침, 구간 순서 할당과 그 검사기다. spill과 회전 레지스터는 없다."),
    ("exact", "하한과 완전 탐색",
     "자원 하한과 경로 하한, 그리고 예산이 명시된 완전 탐색이다. '최적'은 이 기계 모델에서 더 짧은 완료 시간을 모두 배제했다는 뜻이다."),
    ("modulo", "modulo scheduling",
     "주기 스케줄의 의존 부등식, RecMII, modulo 예약표 검사, 창이 제한된 탐색이다. SMS의 구현은 아니다."),
    ("accelerator", "타일 파이프라인",
     "DMA·텐서·벡터 엔진의 작업 단위 모델이다. 완료 토큰으로 시작을 정하고, 엔진과 버퍼 충돌을 검사하고, 2×2 타일을 실제로 계산해 대조한다."),
    ("queues", "유한 큐와 진행성",
     "순서대로 넣는 유한 FIFO에서는 비순환 의존성도 교착할 수 있음을 보이는 작은 실행기다."),
    ("io", "JSON 입출력",
     "프로그램·기계·스케줄의 JSON 형식을 읽고 쓴다. 형식 오류는 계약 위반(LabError)으로 보고한다."),
    ("report", "HTML·SVG 보고서",
     "스케줄에서 timeline SVG와 독립 HTML 보고서를 만든다."),
    ("__main__", "명령줄 진입점",
     "python3 -m vliw_lab의 부명령 axpy, compile, modulo, accelerator, queues를 위 모듈에 연결한다."),
]
CHAPTER = re.compile(r"^ch(\d\d)-[\w-]+\.html$")
SRC = re.compile(r'<pre class="src" data-src="([^"#]+)(?:#([\w.]+))?"')
H2 = re.compile(r'<h2 id="([^"]+)"')


def path_of(module):
    return f"{PACKAGE}/{module}.py"


def imports(module):
    """Sibling modules imported by `from .name import ...`."""
    tree = ast.parse(read(path_of(module)))
    return sorted({n.module for n in ast.walk(tree)
                   if isinstance(n, ast.ImportFrom) and n.level == 1 and n.module})


def citations():
    """{(path, name): [(chapter number, page, section id)]} from the chapters."""
    cited = {}
    for fn in sorted(os.listdir(COURSE)):
        m = CHAPTER.match(fn)
        if not m:
            continue
        with open(os.path.join(COURSE, fn), encoding="utf-8") as f:
            page = f.read()
        events = [(h.start(), "h2", h.group(1), None) for h in H2.finditer(page)]
        events += [(s.start(), "src", s.group(1), s.group(2)) for s in SRC.finditer(page)]
        section = ""
        for _, kind, a, b in sorted(events):
            if kind == "h2":
                section = a
            else:
                entry = (int(m.group(1)), fn, section)
                if entry not in cited.setdefault((a, b), []):
                    cited[a, b].append(entry)
    return cited


def chapter_links(entries):
    return ", ".join(f'<a href="{fn}{"#" + sec if sec else ""}">{no}장</a>' for no, fn, sec in entries)


def graph_svg(names, deps, lines):
    """Layered import graph, transitive imports omitted; the CLI spans the top."""
    core = [n for n in names if n != "__main__"]
    reach = {}

    def closure(n):
        if n not in reach:
            reach[n] = set()
            for d in deps[n]:
                reach[n] |= {d} | closure(d)
        return reach[n]

    direct = {n: [d for d in deps[n] if not any(d in closure(o) for o in deps[n] if o != d)]
              for n in core}
    depth = {}

    def layer(n):
        if n not in depth:
            depth[n] = 1 + max((layer(d) for d in deps[n]), default=-1)
        return depth[n]

    rows = {}
    for n in core:
        rows.setdefault(layer(n), []).append(n)
    width, box_w, box_h, gap_y, top = 880, 150, 48, 46, 84
    levels = max(rows) + 1
    pos = {}
    for level in range(levels):
        row = rows[level]
        if level:    # keep a module near the one it imports, to avoid crossings
            row.sort(key=lambda n: (sum(pos[d][0] for d in direct[n]) / len(direct[n]), core.index(n)))
        step = width / len(row)
        y = top + (levels - 1 - level) * (box_h + gap_y)
        for i, n in enumerate(row):
            pos[n] = (step * (i + 0.5), y)
    height = top + levels * (box_h + gap_y) - gap_y + 16
    out = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="vliw_lab 모듈의 import 관계">',
           '<defs><marker id="ahD" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
           '<path d="M0 0 L8 4 L0 8 z" style="fill:var(--ink-2)"/></marker></defs>',
           f'<rect class="box" x="20" y="14" width="{width - 40}" height="40" rx="8"/>',
           f'<text class="mono" x="36" y="39" font-size="14" font-weight="700">__main__.py</text>',
           f'<text class="muted" x="{width - 36}" y="39" font-size="13" text-anchor="end">'
           f'명령줄 진입점 · 아래 모듈을 모두 import · {lines["__main__"]}줄</text>']
    for n in core:
        x, y = pos[n]
        for d in direct[n]:
            dx, dy = pos[d]
            out.append(f'<path class="arrow" stroke-width="1.5" marker-end="url(#ahD)" '
                       f'd="M{x:.0f} {y + box_h} L{dx:.0f} {dy - 2}"/>')
    for n in core:
        x, y = pos[n]
        out.append(f'<a href="#mod-{n}"><rect class="box" x="{x - box_w / 2:.0f}" y="{y}" width="{box_w}" '
                   f'height="{box_h}" rx="8"/>'
                   f'<text class="mono" x="{x:.0f}" y="{y + 21}" font-size="14" font-weight="700" '
                   f'text-anchor="middle">{n}.py</text>'
                   f'<text class="muted" x="{x:.0f}" y="{y + 38}" font-size="12" text-anchor="middle">'
                   f'{lines[n]}줄</text></a>')
    out.append("</svg>")
    return "".join(out)


def module_section(number, module, title, role, cited):
    path = path_of(module)
    text = read(path)
    defs = definitions(text)
    count = len(text.splitlines())
    anchors = {first: anchor_id(path, name) for name, (first, _) in defs.items()}
    anchors.setdefault(1, anchor_id(path))
    chips = []
    for name, (first, last) in sorted(defs.items(), key=lambda kv: kv[1][0]):
        where = cited.get((path, name))
        note = f' <span class="src-cited">{chapter_links(where)}</span>' if where else ""
        chips.append(f'<li><a href="#{anchor_id(path, name)}"><code>{html.escape(name)}</code></a>'
                     f' <span class="src-lines">{first}–{last}</span>{note}</li>')
    index = f'<ul class="src-index">{"".join(chips)}</ul>' if chips else ""
    uses = imports(module)
    uses_html = (", ".join(f'<a href="#mod-{u}"><code>{u}</code></a>' for u in uses)
                 if uses else "없음(표준 라이브러리만)")
    return f'''
      <h2 id="mod-{module}"><span class="sec">D.{number}</span>{module}.py — {title}</h2>
      <p>{role}</p>
      <p class="src-meta">{count}줄 · import: {uses_html}</p>
      {index}
      <pre class="src" data-src="{path}" data-label="{path} · 1–{count}행"><code style="counter-reset:cl 0">{highlight(text, 1, count, anchors)}</code></pre>
'''


def page():
    names = [m for m, _, _ in MODULES]
    on_disk = sorted(f[:-3] for f in os.listdir(os.path.join(PROJECT, PACKAGE))
                     if f.endswith(".py") and f != "__init__.py")
    if sorted(names) != on_disk:
        raise SystemExit(f"MODULES is out of date: {sorted(set(names) ^ set(on_disk))}")
    deps = {m: imports(m) for m in names}
    lines = {m: len(read(path_of(m)).splitlines()) for m in names}
    cited = citations()
    by_module = {}
    for (path, name), entries in cited.items():
        for entry in entries:
            if entry not in by_module.setdefault(path, []):
                by_module[path].append(entry)
    rows = []
    for number, (module, title, role) in enumerate(MODULES, 2):
        where = sorted(by_module.get(path_of(module), []))
        seen, chapters = set(), []
        for no, fn, _ in where:
            if no not in seen:
                seen.add(no)
                chapters.append(f'<a href="{fn}">{no}장</a>')
        rows.append(f'<tr><td><a href="#mod-{module}"><code>{module}.py</code></a></td><td>{title}</td>'
                    f'<td class="num">{lines[module]}</td><td>{", ".join(chapters) or "—"}</td></tr>')
    sections = "".join(module_section(n, m, t, r, cited) for n, (m, t, r) in enumerate(MODULES, 2))
    total = sum(lines.values())
    return f'''<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>부록 D. toy 구현 소스 · VLIW 컴파일러</title>
<link rel="stylesheet" href="assets/course.css">
<link rel="stylesheet" href="assets/w-core.css">
<link rel="stylesheet" href="assets/w-accel.css">
</head>
<body>
<!-- generated by course/tools/build_code_appendix.py — do not edit -->
<div class="layout">
  <aside class="sidebar" aria-label="목차"></aside>
  <button class="menu-btn" type="button" aria-label="목차 열기">☰ 목차</button>
  <main>
    <article class="content book">
      <div class="chapter-no">부록</div>
      <h1>부록 D. toy 구현 소스</h1>

      <p>본문의 "toy 구현" 상자는 그 절이 설명하는 함수 하나만 보여 준다. 이 부록은 같은 함수가 놓인 파일 전체를 싣는다. toy 프로젝트 <code>vliw-lab</code>의 Python 패키지 <code>vliw_lab</code>은 모듈 {len(names)}개, {total}줄이고 표준 라이브러리만 쓴다. 본문의 상자와 이 부록의 코드는 모두 같은 파일에서 생성하므로 서로 어긋나지 않는다.</p>
      <p>코드는 설명한 계약을 그대로 실행해 보이려고 쓴 것이다. 빠르게 만들지 않았고, 실제 ISA나 하드웨어를 모델링하지도 않는다. 각 모듈 첫머리의 docstring이 그 모듈이 가정하는 계약과 다루지 않는 범위를 적는다.</p>

      <h2 id="map"><span class="sec">D.1</span>모듈 지도</h2>
      <p>그림 D.1은 모듈 사이의 import 관계다. 화살표는 "위 모듈이 아래 모듈을 import한다"는 뜻이고, 다른 경로로 이미 이어진 import는 생략했다. 아래에서 위로 읽으면 본문의 순서와 같다. 기계 모델 위에 스케줄러와 검사기가 서고, 그 위에 실행·수명·탐색이, 다시 그 위에 modulo scheduling이 선다. 타일 파이프라인과 유한 큐는 오류 형식만 기계 모델에서 가져오는 별도의 모델이다.</p>
      <figure class="diagram">
        <div class="diagram-scroll" tabindex="0">{graph_svg(names, deps, lines)}</div>
        <p class="diagram-hint">그림이 넓으면 좌우로 밀어서 본다.</p>
        <figcaption>그림 D.1 <code>vliw_lab</code>의 import 관계. 상자를 누르면 그 모듈의 소스로 간다.</figcaption>
      </figure>
      <div class="tbl-wrap"><table>
        <caption style="caption-side:top;text-align:left;color:var(--ink-3);font-size:14px;padding-bottom:.4rem">표 D.1 모듈과 그것을 인용하는 장</caption>
        <thead><tr><th>모듈</th><th>내용</th><th class="num">줄 수</th><th>본문에서 인용하는 장</th></tr></thead>
        <tbody>
          {"".join(rows)}
        </tbody>
      </table></div>
      <p>각 절은 모듈의 정의 목록으로 시작한다. 이름 옆의 숫자는 줄 범위이고, 그 뒤의 장 번호는 본문에서 그 정의를 그대로 인용하는 절로 가는 링크다. 왼쪽 여백의 줄 번호는 파일의 실제 줄 번호와 같다.</p>
{sections}
      <h2 id="run"><span class="sec">D.{len(MODULES) + 2}</span>실행해 보기</h2>
      <p>설치할 것은 없다. Python 3.9 이상이면 프로젝트 루트에서 바로 실행된다. 과제와 채점 방법은 <a href="14-lab.html">부록 A</a>에 있다.</p>
<pre><code>python3 -m vliw_lab axpy --n 8                 # list scheduling, 14 cycle
python3 -m vliw_lab compile examples/greedy-trap.json --algorithm exact
python3 -m vliw_lab modulo --kernel recurrence # II = RecMII = 3
python3 -m vliw_lab accelerator --jitter       # 완료 토큰으로 시작하는 타일 파이프라인
python3 -m vliw_lab queues --depth 1           # 교착, exit code 2
python3 -m unittest discover -s tests          # 단위 테스트</code></pre>
      <p>exit code 2와 <code>REJECTED: …</code>는 계약 위반을 의도대로 거부했다는 뜻이다.</p>
    </article>
  </main>
</div>
<script src="assets/refs.js"></script>
<script src="assets/cite-index.js"></script>
<script src="assets/course.js"></script>
<script src="assets/engine-core.js"></script>
<script src="assets/engine-accel.js"></script>
<script src="assets/w-core.js"></script>
<script src="assets/w-accel.js"></script>
</body>
</html>
'''


def main():
    target = os.path.join(COURSE, APPENDIX)
    new = page()
    old = open(target, encoding="utf-8").read() if os.path.exists(target) else ""
    if new != old:
        with open(target, "w", encoding="utf-8") as f:
            f.write(new)
    print(f"{APPENDIX}: {len(new.splitlines())} lines, {'updated' if new != old else 'unchanged'}")


if __name__ == "__main__":
    sys.exit(main())
