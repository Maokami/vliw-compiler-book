"""Independently check the declared Appendix B model, not a physical processor."""
from collections import Counter
from itertools import product
import math
import unittest

BASE = {'L': 0, 'PX': 0, 'M': 2, 'C': 3, 'B': 4, 'A': 5, 'S': 6, 'PY': 6}
EXTENDED = {'L': 0, 'M': 2, 'A': 5, 'S': 6}
LATENCY = {'L': 2, 'M': 3, 'A': 1, 'S': 1, 'PX': 1, 'PY': 1, 'C': 1, 'B': 1}
RESOURCE = {'L': 'LD', 'M': 'MUL', 'A': 'ADD', 'S': 'ST', 'PX': 'ADD', 'PY': 'ADD', 'C': 'ADD', 'B': 'BR'}
DATA_EDGES = [('L', 'M', 2, 0), ('M', 'A', 3, 0), ('A', 'S', 1, 0)]


def elapsed(schedule, ii, n):
    return max(offset + (n - 1) * ii + LATENCY[op] for op, offset in schedule.items())


def lifetime(kind, iteration, ii):
    start, end = {'L': (1, 3), 'M': (3, 6), 'A': (6, 7)}[kind]
    return start + iteration * ii, end + iteration * ii


class AppendixModels(unittest.TestCase):
    def test_declared_modulo_schedules_satisfy_dependency_and_resource_conditions(self):
        extra = [('PX', 'PX', 1, 1), ('PY', 'PY', 1, 1), ('PX', 'L', 1, 1),
                 ('PY', 'S', 1, 1), ('L', 'PX', 0, 0), ('S', 'PY', 0, 0),
                 ('C', 'C', 1, 1), ('C', 'B', 1, 0)]
        for schedule, ii, edges, expected in [(BASE, 4, DATA_EDGES + extra, (35, 403)),
                                             (EXTENDED, 1, DATA_EDGES + [('L', 'L', 1, 1), ('S', 'S', 1, 1)], (14, 106))]:
            for u, v, delay, distance in edges:
                self.assertGreaterEqual(schedule[v] - schedule[u] + distance * ii, delay)
            demand = Counter((RESOURCE[op], t % ii) for op, t in schedule.items())
            issue = Counter(t % ii for t in schedule.values())
            self.assertLessEqual(max(demand.values()), 1)
            self.assertLessEqual(max(issue.values()), 4)
            self.assertEqual(tuple(elapsed(schedule, ii, n) for n in (8, 100)), expected)

    def test_leq_physical_names_cover_the_mve_period_without_interference(self):
        for ii, expected in [(1, 6), (2, 3)]:
            intervals = []
            for i in range(50):
                for kind in ('L', 'M', 'A'):
                    register = (3 + i % 3 if kind == 'M' else i % 3) if ii == 1 else (0 if kind == 'L' else 1 + i % 2)
                    start, end = lifetime(kind, i, ii)
                    intervals.append((start, end, register, kind, i))
            peak = 0
            for cycle in range(max(end for _, end, *_ in intervals)):
                live = [row for row in intervals if row[0] <= cycle < row[1]]
                self.assertEqual(len(live), len({row[2] for row in live}), (ii, cycle, live))
                peak = max(peak, len(live))
            self.assertEqual(peak, expected)
            self.assertEqual(peak + 2, 8 if ii == 1 else 5)

    def test_unrolled_code_size_and_remainder_cost_are_counted_separately(self):
        for ii, copies, expected in [(1, 3, (6, 3, 6, 36, 0, 112)), (2, 2, (6, 4, 5, 20, 2, 210))]:
            stages = max(t // ii for t in EXTENDED.values()) + 1
            iterations = stages + copies - 1
            length = elapsed(EXTENDED, ii, iterations)
            rows = Counter(t + i * ii for i in range(iterations) for t in EXTENDED.values())
            prologue, kernel = (stages - 1) * ii, copies * ii
            epilogue = length - prologue - kernel
            empty = sum(cycle not in rows for cycle in range(length))
            remainder = (100 - stages + 1) % copies
            peeled = remainder * elapsed(EXTENDED, ii, 1) + elapsed(EXTENDED, ii, 100 - remainder)
            self.assertEqual((prologue, kernel, epilogue, sum(rows.values()), empty, peeled), expected)
            self.assertEqual(length * 4, 60)
            self.assertEqual(sum(rows.values()) + empty, 36 if ii == 1 else 22)

    def test_cluster_input_placement_changes_the_best_schedule(self):
        def best(d_side):
            best_time = math.inf
            for times in product(range(3), repeat=3):
                for sides in product('AB', repeat=3):
                    operations = dict(zip('efg', zip(times, sides)))
                    locations = {'a': 'A', 'b': 'A', 'c': 'A', 'd': d_side}
                    resources, paths = Counter(), Counter()
                    legal = True
                    for op, inputs in [('e', ('a', 'b')), ('f', ('c', 'd')), ('g', ('e', 'f'))]:
                        t, side = operations[op]
                        if any(value in operations and operations[value][0] + 1 > t for value in inputs):
                            legal = False
                            break
                        remote = sum(locations[value] != side for value in inputs)
                        if remote > 1:
                            legal = False
                            break
                        resources[side, t] += 1
                        paths[side, t] += remote
                        locations[op] = side
                    if legal and max(resources.values()) <= 1 and max(paths.values()) <= 1:
                        best_time = min(best_time, operations['g'][0] + 1)
            return best_time
        self.assertEqual(best('A'), 3)
        self.assertEqual(best('B'), 2)


if __name__ == '__main__':
    unittest.main()
