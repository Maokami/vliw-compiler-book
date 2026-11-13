import unittest
from dataclasses import replace
from vliw_lab.model import LabError
from vliw_lab.accelerator import (Timeline, tile_tasks, static_schedule, token_schedule,
                                  jitter_durations, validate_timeline, check_tiles)
from vliw_lab.queues import admission_example, run_queues


class AcceleratorTests(unittest.TestCase):
    def test_nominal_pipeline(self):
        tasks=tile_tasks()
        timeline=static_schedule(tasks)
        self.assertEqual(timeline.makespan,45)
        self.assertEqual([timeline.starts[f'T{i}'] for i in range(6)],[4,10,16,22,28,34])
        self.assertEqual(check_tiles(tasks,timeline)[5],((6,0),(21,21)))

    def test_one_buffer_reduces_overlap(self):
        one,two=tile_tasks(buffers=1),tile_tasks(buffers=2)
        self.assertGreater(static_schedule(one).makespan,static_schedule(two).makespan)
        check_tiles(one,static_schedule(one))

    def test_shared_dma_is_serialized(self):
        tasks=tile_tasks(shared_dma=True)
        timeline=static_schedule(tasks)
        self.assertEqual(timeline.makespan,49)
        check_tiles(tasks,timeline)

    def test_missing_reuse_dependencies(self):
        tasks=tile_tasks(reuse_edges=False)
        with self.assertRaisesRegex(LabError,'buffer lifetime'):
            check_tiles(tasks,static_schedule(tasks))

    def test_static_plan_breaks_under_jitter(self):
        tasks=tile_tasks()
        timeline=Timeline(static_schedule(tasks).starts,jitter_durations(tasks))
        with self.assertRaisesRegex(LabError,'completion token'):
            check_tiles(tasks,timeline)

    def test_tokens_adapt_to_actual_completion(self):
        for shared in (False,True):
            for buffers in (1,2,3):
                tasks=tile_tasks(9,buffers,shared)
                for seed in range(12):
                    timeline=token_schedule(tasks,jitter_durations(tasks,seed))
                    self.assertEqual(len(check_tiles(tasks,timeline)),9)

    def test_zero_tiles(self):
        tasks=tile_tasks(0)
        self.assertEqual(check_tiles(tasks,static_schedule(tasks)),{})

    def test_cycle_is_reported(self):
        tasks=list(tile_tasks(1))
        tasks[0]=replace(tasks[0],deps=('S0',))
        with self.assertRaisesRegex(LabError,'deadlock'):
            token_schedule(tasks)


class QueueTests(unittest.TestCase):
    def test_acyclic_graph_can_deadlock(self):
        result=run_queues(admission_example(),1)
        self.assertEqual(result.status,'deadlock')
        self.assertTrue(any('FIFO full' in line for line in result.trace))

    def test_extra_capacity_resolves_example(self):
        result=run_queues(admission_example(),2)
        self.assertEqual(result.status,'completed')
        self.assertEqual(result.cycles,3)

    def test_admission_order_resolves_example(self):
        a,b,c=admission_example()
        result=run_queues((c,a,b),1)
        self.assertEqual(result.status,'completed')
