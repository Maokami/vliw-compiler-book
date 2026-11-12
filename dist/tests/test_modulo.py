from collections import Counter
import unittest
from vliw_lab.model import Edge, LabError, Machine, Op, Spec, Use, tiny_machine
from vliw_lab.modulo import (Loop, axpy_loop, recurrence_loop, recurrence_bound,
                              modulo_schedule, validate_modulo)


class ModuloTests(unittest.TestCase):
    def test_axpy(self):
        result=modulo_schedule(axpy_loop(),tiny_machine())
        self.assertEqual((result.res_mii,result.rec_mii,result.ii),(1,0,1))
        self.assertEqual(result.starts,{'L':0,'M':2,'A':5,'S':6})
        self.assertTrue(result.rate_optimal)

    def test_recurrence(self):
        result=modulo_schedule(recurrence_loop(),tiny_machine())
        self.assertEqual(result.ii,3)
        self.assertEqual(result.rec_mii,3)

    def test_distance_two_cycle(self):
        loop=Loop((Op('x','load'),Op('y','mul')),
                  (Edge('x','y',2),Edge('y','x',3,2)))
        self.assertEqual(recurrence_bound(loop),3)

    def test_zero_distance_cycle_is_invalid(self):
        loop=Loop((Op('x','mul'),),(Edge('x','x',3,0),))
        with self.assertRaisesRegex(LabError,'zero-distance'):
            modulo_schedule(loop,tiny_machine())

    def test_resource_lower_bound(self):
        result=modulo_schedule(axpy_loop(),tiny_machine(shared_memory=True))
        self.assertEqual(result.res_mii,2)
        self.assertEqual(result.ii,2)
        self.assertTrue(result.rate_optimal)

    def test_occupancy_across_iterations(self):
        m=Machine({'mul':Spec(3,(Use('M',duration=3),))},{'M':1})
        loop=Loop((Op('x','mul'),),())
        with self.assertRaisesRegex(LabError,'modulo resource'):
            validate_modulo(loop,m,{'x':0},2)
        self.assertEqual(modulo_schedule(loop,m).ii,3)

    def test_recurrence_violation_rejected(self):
        with self.assertRaisesRegex(LabError,'modulo dependence'):
            validate_modulo(recurrence_loop(),tiny_machine(),{'R':0},1)

    def test_search_window_is_not_global_infeasibility(self):
        result=modulo_schedule(axpy_loop(),tiny_machine(),max_ii=1,max_stages=2)
        self.assertEqual(result.status,'no_solution_in_window')
        self.assertIsNone(result.starts)
        self.assertIsNotNone(modulo_schedule(axpy_loop(),tiny_machine(),max_ii=1,max_stages=8).starts)

    def test_search_budget(self):
        result=modulo_schedule(axpy_loop(),tiny_machine(),budget=0)
        self.assertEqual(result.status,'budget_exhausted')
        self.assertFalse(result.rate_optimal)

    def test_periodic_checker_against_expanded_timeline(self):
        for shared in (False,True):
            m=tiny_machine(shared_memory=shared)
            loop=axpy_loop()
            result=modulo_schedule(loop,m)
            occupied=Counter()
            for iteration in range(-20,21):
                for op in loop.ops:
                    start=result.starts[op.id]+iteration*result.ii
                    occupied['issue',start]+=1
                    for use in m.specs[op.opcode].uses:
                        for offset in range(use.offset,use.offset+use.duration):
                            occupied[use.resource,start+offset]+=use.amount
                    if op.array in m.banks:
                        occupied[m.banks[op.array],start]+=1
            for (resource,t),n in occupied.items():
                if 0<=t<result.ii:
                    self.assertLessEqual(n, m.issue_width if resource=='issue' else m.capacities[resource])
