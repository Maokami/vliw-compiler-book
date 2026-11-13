"""Offline HTML/SVG evidence generated from schedules, without dependencies."""
from html import escape
from pathlib import Path
from .schedule import makespan

COLORS = {"LD": "#2563eb", "MUL": "#7c3aed", "ADD": "#0d9488", "ST": "#d97706",
          "LOAD": "#2563eb", "TENSOR": "#7c3aed", "VECTOR": "#0d9488", "STORE": "#d97706", "DMA": "#2563eb"}


def timeline_svg(items, title="Execution timeline"):
    """items = (id, resource/lane, start, end). Bars show latency, not port occupancy."""
    lanes = list(dict.fromkeys(lane for _, lane, _, _ in items))
    end = max((e for _, _, _, e in items), default=1)
    # Stack overlapping latencies within the same issue slot into sublanes.
    rows, row_ends, placed = [], {}, []
    for name, lane, start, finish in sorted(items, key=lambda x: (lanes.index(x[1]), x[2], x[0])):
        sub = 0
        while row_ends.get((lane, sub), -1) > start:
            sub += 1
        key = (lane, sub)
        if key not in rows:
            rows.append(key)
        row_ends[key] = finish
        placed.append((name, key, start, finish))
    scale = max(8, min(42, 1100 / max(end, 1)))
    width, height = 120 + end * scale, 70 + len(rows) * 42
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{escape(title)}" viewBox="0 0 {width} {height}">',
           f'<title>{escape(title)}</title>', '<rect width="100%" height="100%" fill="#fff"/>']
    step = max(1, (end + 29) // 30)
    for t in range(0, end + 1, step):
        x = 100 + t * scale
        out.append(f'<path d="M{x} 30V{height-15}" stroke="#e2e8f0"/>')
        out.append(f'<text x="{x}" y="20" text-anchor="middle" font-size="12" fill="#475569">{t}</text>')
    for row, key in enumerate(rows):
        y = 40 + row * 42
        out.append(f'<text x="5" y="{y+20}" font-size="12" fill="#334155">{escape(key[0])} [{key[1]}]</text>')
    for name, key, start, finish in placed:
        y = 40 + rows.index(key) * 42
        x, w = 100 + start * scale, max(3, (finish - start) * scale - 2)
        color = COLORS.get(key[0], "#475569")
        out.append(f'<g><title>{escape(name)}: [{start},{finish})</title><rect x="{x}" y="{y}" width="{w}" height="30" rx="4" fill="{color}"/>')
        out.append(f'<text x="{x+w/2}" y="{y+20}" text-anchor="middle" font-size="11" fill="white">{escape(name)}</text></g>')
    out.append('</svg>')
    return "".join(out)


def program_items(program, machine, schedule):
    return [(op.id, machine.specs[op.opcode].uses[0].resource,
             schedule.starts[op.id], schedule.starts[op.id] + machine.specs[op.opcode].latency)
            for op in program.ops]


def task_items(tasks, timeline):
    return [(t.id, t.engine, timeline.starts[t.id], timeline.end(t.id)) for t in tasks]


def write_report(path, title, items, notes=()):
    rows = "".join(f"<tr><td>{escape(name)}</td><td>{escape(lane)}</td><td>{start}</td><td>{end}</td></tr>"
                   for name, lane, start, end in sorted(items, key=lambda x: (x[2], x[0])))
    notes_html = "".join(f"<li>{escape(note)}</li>" for note in notes)
    body = f'''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title><style>
body{{margin:0;background:#f1f5f9;color:#0f172a;font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
main{{max-width:1200px;margin:40px auto;padding:24px}}h1{{font-size:30px;line-height:1.3}}.card{{background:white;border:1px solid #cbd5e1;border-radius:12px;padding:24px;margin:24px 0}}
.scroll{{overflow-x:auto}}svg{{min-width:750px;width:100%;font-family:monospace}}table{{border-collapse:collapse;width:100%}}th,td{{text-align:left;padding:8px 12px;border-bottom:1px solid #e2e8f0}}th{{background:#f8fafc}}code{{font-family:monospace}}.eyebrow{{color:#475569;font-weight:600}}
</style><main><p class="eyebrow">VLIW LAB · 실행 모델에서 생성한 결과</p><h1>{escape(title)}</h1>
<p>가로축은 cycle, 구간은 [발행, 완료)입니다. 막대는 latency를 보여 줍니다. 같은 발행 슬롯의 겹친 막대는 pipelined 연산이며, 자원 포트 점유와 같지 않습니다.</p>
<div class="card"><ul>{notes_html}</ul></div><div class="card scroll">{timeline_svg(items, title)}</div>
<div class="card"><table><thead><tr><th>연산</th><th>자원/슬롯</th><th>발행</th><th>완료</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>toy 모델의 실행 결과입니다. 실제 ISA 인코딩, RTL 및 실리콘 성능을 검증하지 않습니다.</p></main></html>'''
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    return target
