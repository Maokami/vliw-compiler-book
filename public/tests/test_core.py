import itertools
import random
import unittest
from dataclasses import replace
from pathlib import Path
from vliw_lab.model import (Edge, LabError, Machine, Op, Program, Spec, Use,
                            axpy, dependencies, tiny_machine)
from vliw_lab.schedule import (Schedule, compile_program, list_schedule, makespan,
                              serial_schedule, validate)
from vliw_lab.simulate import differential_check, reference
from vliw_lab.exact import exact_schedule, lower_bound
from vliw_lab.io import load_program
from vliw_lab.registers import (Interval, allocate, live_intervals,
                                peak_pressure, validate_allocation)

ROOT = Path(__file__).resolve().parents[1]


class FiniteTests(unittest.TestCase):
    def test_axpy_known_schedule_and_outputs(self):
        p, m = axpy(8), tiny_machine()
        s = compile_program(p, m)
        self.assertEqual(makespan(p.ops, m, s), 14)
        self.assertEqual(s.starts['M4'], 6)
        self.assertEqual(s.starts['A1'], 6)
        self.assertEqual(s.starts['S0'], 6)
        self.assertEqual(differential_check(p, m, s)['y'], [10,13,16,19,22,25,28,31])
        self.assertEqual(makespan(p.ops, m, serial_schedule(p, m)), 56)

    def test_empty_and_small_trip_counts(self):
        for n in range(12):
            p, m = axpy(n), tiny_machine()
            s = compile_program(p, m)
            self.assertEqual(makespan(p.ops, m, s), n + 6 if n else 0)
            differential_check(p, m, s)

    def test_unsigned_wrap(self):
        p, m = axpy(2, a=0xffffffff, b=2), tiny_machine()
        self.assertEqual(differential_check(p, m, compile_program(p, m))['y'], [1,0])

    def test_latency_corruption_rejected(self):
        p, m = axpy(2), tiny_machine()
        starts = dict(compile_program(p,m).starts)
        starts['M0'] = 1
        with self.assertRaisesRegex(LabError, 'dependence L0->M0'):
            differential_check(p,m,Schedule(starts))

    def test_resource_corruption_rejected(self):
        p, m = axpy(2), tiny_machine()
        starts = dict(compile_program(p,m).starts)
        starts['L1'] = 0
        with self.assertRaisesRegex(LabError, 'resource LD'):
            validate(p.ops,dependencies(p,m),m,Schedule(starts))

    def test_unknown_and_missing_schedule_entries(self):
        p, m = axpy(1), tiny_machine()
        s = dict(compile_program(p,m).starts)
        for bad in ({**s, 'extra': 0}, {k:v for k,v in s.items() if k!='S0'}):
            with self.assertRaises(LabError):
                validate(p.ops, dependencies(p,m), m, Schedule(bad))

    def test_offset_resource_conflict(self):
        m = Machine({'add': Spec(3,(Use('WB',2),)), 'mul': Spec(2,(Use('WB',1),))}, {'WB':1})
        ops = (Op('a','add'),Op('b','mul'))
        with self.assertRaisesRegex(LabError, 'resource WB at cycle 2'):
            validate(ops,(),m,Schedule({'a':0,'b':1}))
        validate(ops,(),m,list_schedule(ops,(),m))

    def test_nonpipelined_multiplier(self):
        p, m = axpy(5), tiny_machine(mul_interval=3)
        s = compile_program(p,m)
        starts = sorted(s.starts[o.id] for o in p.ops if o.opcode=='mul')
        self.assertTrue(all(b-a>=3 for a,b in zip(starts,starts[1:])))
        differential_check(p,m,s)

    def test_infeasible_single_instruction_fails_without_hanging(self):
        m = Machine({'add':Spec(1,(Use('X'),Use('X')))}, {'X':1})
        with self.assertRaisesRegex(LabError,'in isolation'):
            list_schedule((Op('a','add'),),(),m)

    def test_memory_raw_war_waw(self):
        m = tiny_machine()
        p = Program((Op('l0','load',array='x',index=0),
                     Op('s0','store',(11,),'x',0),
                     Op('s1','store',(13,),'x',0),
                     Op('l1','load',array='x',index=0),
                     Op('s2','store',('l0',),'y',0),
                     Op('s3','store',('l1',),'y',1)), {'x':(7,), 'y':(0,0)})
        edges = {(e.src,e.dst) for e in dependencies(p,m)}
        self.assertTrue({('l0','s0'),('s0','s1'),('s1','l1')} <= edges)
        self.assertEqual(differential_check(p,m,compile_program(p,m))['y'],[7,13])

    def test_bad_source_programs(self):
        m = tiny_machine()
        bad = [Program((Op('a','add',('future',1)),)),
               Program((Op('a','load',array='x',index=-1),),{'x':(0,)}),
               Program((Op('a','copy',(1,)),Op('a','copy',(2,)))),
               Program((Op('s','store',(1,),'y',0),Op('x','copy',('s',))),{'y':(0,)})]
        for p in bad:
            with self.assertRaises(LabError):
                dependencies(p,m)

    def test_random_semantic_differential(self):
        rng, m = random.Random(508), tiny_machine()
        for _ in range(60):
            ops = [Op('l','load',array='x',index=0)]
            for i in range(7):
                operands = [rng.choice(ops).id, rng.randrange(2**32)]
                ops.append(Op(f'n{i}',rng.choice(['add','mul']),tuple(operands)))
            ops.append(Op('s','store',(ops[-1].id,),'y',0))
            p = Program(tuple(ops),{'x':(rng.randrange(2**32),),'y':(0,)})
            differential_check(p,m,compile_program(p,m))


class ExactTests(unittest.TestCase):
    def test_greedy_trap(self):
        p, m = load_program(ROOT/'examples/greedy-trap.json'), tiny_machine()
        result = exact_schedule(p.ops,dependencies(p,m),m)
        self.assertEqual(makespan(p.ops,m,compile_program(p,m)),8)
        self.assertEqual((result.status,result.lower_bound,result.upper_bound),('optimal',7,7))
        self.assertEqual(differential_check(p,m,result.schedule)['y'],[4,2,2])

    def test_budget_returns_feasible_not_optimal(self):
        p, m = load_program(ROOT/'examples/greedy-trap.json'), tiny_machine()
        result = exact_schedule(p.ops,dependencies(p,m),m,budget=0)
        self.assertEqual(result.status,'budget_exhausted')
        self.assertLess(result.lower_bound,result.upper_bound)
        differential_check(p,m,result.schedule)

    def test_against_independent_cartesian_enumeration(self):
        # Independent occupancy/dependence checks, not validate() or fits().
        rng = random.Random(9)
        m = Machine({'copy':Spec(1,(Use('X'),)), 'mul':Spec(2,(Use('Y'),))}, {'X':1,'Y':1})
        for _ in range(15):
            ops = tuple(Op(str(i),rng.choice(['copy','mul'])) for i in range(4))
            edges = tuple(Edge(str(i),str(j),m.specs[ops[i].opcode].latency)
                          for i in range(4) for j in range(i+1,4) if rng.random()<.3)
            result = exact_schedule(ops,edges,m)
            best = 10
            for values in itertools.product(range(6), repeat=4):
                if any(values[int(e.dst)]<values[int(e.src)]+e.latency for e in edges):
                    continue
                if any(values[i]==values[j] and ops[i].opcode==ops[j].opcode
                       for i in range(4) for j in range(i+1,4)):
                    continue
                best = min(best,max(values[i]+m.specs[o.opcode].latency for i,o in enumerate(ops)))
            self.assertEqual(result.status,'optimal')
            self.assertEqual(result.upper_bound,best)


class RegisterTests(unittest.TestCase):
    def test_pressure_and_allocation(self):
        p,m=axpy(8),tiny_machine()
        intervals=live_intervals(p,m,compile_program(p,m))
        self.assertEqual(peak_pressure(intervals),9)
        validate_allocation(intervals,allocate(intervals,9),9)
        with self.assertRaisesRegex(LabError,'register pressure'):
            allocate(intervals,8)

    def test_touching_intervals_can_reuse(self):
        xs=(Interval('a',0,2),Interval('b',2,4))
        self.assertEqual(peak_pressure(xs),1)
        self.assertEqual(allocate(xs,1),{'a':0,'b':0})

    def test_corrupt_register_assignment(self):
        xs=(Interval('a',0,3),Interval('b',2,4))
        with self.assertRaisesRegex(LabError,'overlap'):
            validate_allocation(xs,{'a':0,'b':0},2)
