"""Run selected learner contracts; reference mode checks the supplied solutions."""
import argparse
import importlib
from vliw_lab.model import Edge, Machine, Op, Spec, Use, axpy, tiny_machine
from vliw_lab.registers import Interval
from vliw_lab.queues import admission_example, run_queues


def cases(module):
    return {
        1: lambda: module.raw_edges(axpy(1)) == {('L0','M0'),('M0','A0'),('A0','S0')},
        2: lambda: (module.ready_at((Op('a','copy'),Op('b','mul')), (Edge('a','b',3),), {'a':0},2)==set()
                    and module.ready_at((Op('a','copy'),Op('b','mul')), (Edge('a','b',3),), {'a':0},3)=={'b'}),
        3: lambda: (not module.dependence_ok((Edge('r','r',3,1),),{'r':0},2)
                    and module.dependence_ok((Edge('r','r',3,1),),{'r':0},3)
                    and not module.dependence_ok((Edge('a','b',2),),{'a':0,'b':1},4)),
        4: lambda: (module.pressure((Interval('a',0,2),Interval('b',2,4)))==1
                    and module.pressure((Interval('a',0,3),Interval('b',2,4)))==2
                    and module.pressure(())==0),
        5: lambda: (module.reuse_edges(3,2)=={('T0','L2'),('S0','T2')}
                    and module.reuse_edges(1,2)==set()
                    and len(module.reuse_edges(6,1))==10),
        6: lambda: check_admission(module),
        7: lambda: (module.resource_bound(axpy(4).ops,tiny_machine())==4
                    and module.resource_bound(axpy(4).ops,tiny_machine(shared_memory=True))==8
                    and module.resource_bound((Op('m','mul'),),Machine({'mul':Spec(3,(Use('M',duration=3),))},{'M':1}))==3),
    }


def check_admission(module):
    commands = admission_example()
    order = module.admission_order(commands)
    if len(order)!=len(commands) or set(order)!={c.id for c in commands}:
        return False
    by_id={c.id:c for c in commands}
    return run_queues(tuple(by_id[i] for i in order),1).status=='completed'


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--reference',action='store_true')
    p.add_argument('--exercise',type=int,choices=range(1,8))
    args=p.parse_args()
    module=importlib.import_module('exercises.solutions' if args.reference else 'exercises.answers')
    failed=0
    for number,check in cases(module).items():
        if args.exercise is not None and number!=args.exercise:
            continue
        try:
            passed=check()
            print(f'exercise {number}: ' + ('PASS' if passed else 'FAIL (contract mismatch)'))
            failed+=not passed
        except NotImplementedError as exc:
            print(f'exercise {number}: TODO ({exc})')
            failed+=1
        except Exception as exc:
            print(f'exercise {number}: FAIL ({type(exc).__name__}: {exc})')
            failed+=1
    return 1 if failed else 0


if __name__=='__main__':
    raise SystemExit(main())
