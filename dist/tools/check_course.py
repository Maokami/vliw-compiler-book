"""Check local Markdown links, documented CLI scenarios and exercise contracts."""
import json
from pathlib import Path
import re
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
failures=[]
scenarios=[
    (['-m','unittest','discover','-s','tests'],0),
    (['-m','exercises.check','--reference'],0),
    (['-m','exercises.check','--exercise','1'],1),
    (['-m','vliw_lab','axpy','--n','8'],0),
    (['-m','vliw_lab','axpy','--registers','8'],2),
    (['-m','vliw_lab','axpy','--registers','9'],0),
    (['-m','vliw_lab','modulo'],0),
    (['-m','vliw_lab','modulo','--kernel','recurrence'],0),
    (['-m','vliw_lab','modulo','--budget','0'],2),
    (['-m','vliw_lab','compile','examples/greedy-trap.json','--algorithm','exact'],0),
    (['-m','vliw_lab','accelerator','--jitter'],0),
    (['-m','vliw_lab','accelerator','--mode','static','--jitter'],2),
    (['-m','vliw_lab','accelerator','--drop-reuse'],2),
    (['-m','vliw_lab','queues','--depth','1'],2),
    (['-m','vliw_lab','queues','--depth','2'],0),
    (['-m','vliw_lab','queues','--producer-first'],0),
    (['tools/experiments.py'],0),
]
evidence=[]
for args,expected in scenarios:
    result=subprocess.run([sys.executable]+args,cwd=root,text=True,capture_output=True,timeout=30)
    ok=result.returncode==expected
    evidence.append({'command':'python3 '+' '.join(args),'expected_exit':expected,'actual_exit':result.returncode,'pass':ok,'stdout':result.stdout,'stderr':result.stderr})
    print(('PASS ' if ok else 'FAIL ')+' '.join(args))
    if not ok:
        failures.append(evidence[-1])
for doc in root.rglob('*.md'):
    for target in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf-8')):
        if target.startswith(('https://','http://','#')):
            continue
        path=target.split('#')[0]
        if not (doc.parent/path).exists():
            failures.append(f'broken link {doc.relative_to(root)} -> {target}')
(root/'build').mkdir(exist_ok=True)
(root/'build/verification.json').write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
for failure in failures:
    print(failure)
print(f'{len(scenarios)} scenarios; local links checked; failures={len(failures)}')
raise SystemExit(1 if failures else 0)
