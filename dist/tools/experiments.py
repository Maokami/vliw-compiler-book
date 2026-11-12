"""Reproducible measurements of the documented toy models."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from vliw_lab.model import axpy,tiny_machine,dependencies
from vliw_lab.schedule import compile_program,serial_schedule,makespan
from vliw_lab.simulate import differential_check
from vliw_lab.exact import exact_schedule
from vliw_lab.io import load_program
from vliw_lab.accelerator import tile_tasks,static_schedule,token_schedule,jitter_durations,check_tiles
from vliw_lab.report import write_report,program_items,task_items,timeline_svg

root=Path(__file__).resolve().parents[1]
rows=[]
p,m=axpy(8),tiny_machine()
for name,s in [('axpy_serial',serial_schedule(p,m)),('axpy_list',compile_program(p,m))]:
    differential_check(p,m,s)
    rows.append({'model':'finite_u32','case':name,'cycles':makespan(p.ops,m,s),'check':'pass'})
s=compile_program(p,m)
write_report(root/'build/axpy.html','AXPY — 8 iterations',program_items(p,m,s),['8 iterations, 14 cycles; u32 outputs checked'])
(root/'docs/figures/axpy.svg').write_text(timeline_svg(program_items(p,m,s),'AXPY pipeline'),encoding='utf-8')
p=load_program(root/'examples/greedy-trap.json')
for name,s in [('greedy',compile_program(p,m)),('exact',exact_schedule(p.ops,dependencies(p,m),m).schedule)]:
    differential_check(p,m,s)
    rows.append({'model':'finite_u32','case':name,'cycles':makespan(p.ops,m,s),'check':'pass'})
for shared,buffers,jitter in [(False,2,False),(True,2,False),(False,1,False),(False,2,True)]:
    tasks=tile_tasks(buffers=buffers,shared_dma=shared)
    timeline=token_schedule(tasks,jitter_durations(tasks)) if jitter else static_schedule(tasks)
    check_tiles(tasks,timeline)
    rows.append({'model':'tile_completion','shared_dma':shared,'buffers':buffers,'jitter':jitter,'cycles':timeline.makespan,'check':'pass'})
    if not shared and buffers==2 and not jitter:
        write_report(root/'build/accelerator.html','DMA · Tensor · Vector',task_items(tasks,timeline),['6 tiles; 45 cycles; matrix outputs checked'])
        (root/'docs/figures/accelerator.svg').write_text(timeline_svg(task_items(tasks,timeline),'Tile pipeline'),encoding='utf-8')
target=root/'build/experiments.json'
target.parent.mkdir(parents=True,exist_ok=True)
target.write_text(json.dumps(rows,indent=2)+'\n',encoding='utf-8')
print(json.dumps(rows,indent=2))
print('saved',target)
