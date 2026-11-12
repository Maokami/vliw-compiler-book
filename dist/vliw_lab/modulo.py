"""Periodic schedules, recurrence bounds and a bounded finite-domain search.

An operation v in iteration k issues at s[v] + k*II. Edges u->v of distance d
require s[v] + d*II >= s[u] + latency. This is NOT an implementation of SMS.
"""
from collections import defaultdict
from dataclasses import dataclass
from typing import Mapping, Optional, Tuple
from .model import Edge, LabError, Op, capacity, reservations
from .exact import resource_bound
from .schedule import fits, reserve


@dataclass(frozen=True)
class Loop:
    ops: Tuple[Op, ...]
    edges: Tuple[Edge, ...]

    def validate(self, machine):
        ids = {op.id for op in self.ops}
        if len(ids) != len(self.ops):
            raise LabError("duplicate loop operation")
        if any(op.opcode not in machine.specs for op in self.ops):
            raise LabError("unknown loop opcode")
        for e in self.edges:
            if e.src not in ids or e.dst not in ids or e.latency < 0 or e.distance < 0:
                raise LabError("invalid loop dependence")


@dataclass(frozen=True)
class ModuloResult:
    starts: Optional[Mapping[str, int]]
    ii: Optional[int]
    res_mii: int
    rec_mii: int
    status: str
    nodes: int
    max_stages: int

    @property
    def rate_optimal(self):
        return self.ii is not None and self.ii == max(1, self.res_mii, self.rec_mii)


def _dependence_feasible(loop, ii):
    """Difference constraints: an improvement on pass |V| implies a positive cycle."""
    s = {op.id: 0 for op in loop.ops}
    for _ in loop.ops:
        changed = False
        for e in loop.edges:
            bound = s[e.src] + e.latency - e.distance * ii
            if s[e.dst] < bound:
                s[e.dst] = bound
                changed = True
        if not changed:
            return True
    return not loop.ops


def recurrence_bound(loop):
    # A feasible positive-distance simple cycle has ratio <= sum(edge latencies).
    # If even that II fails, a positive-latency zero-distance cycle is present.
    for ii in range(sum(e.latency for e in loop.edges) + 2):
        if _dependence_feasible(loop, ii):
            return ii
    raise LabError("unsatisfiable zero-distance dependence cycle")


def validate_modulo(loop, machine, starts, ii):
    loop.validate(machine)
    if type(ii) is not int or ii < 1:
        raise LabError("II must be a positive integer")
    if set(starts) != {op.id for op in loop.ops}:
        raise LabError("modulo schedule must cover all operations")
    if any(type(t) is not int or t < 0 for t in starts.values()):
        raise LabError("invalid modulo issue time")
    for e in loop.edges:
        gap = starts[e.dst] + e.distance * ii - starts[e.src]
        if gap < e.latency:
            raise LabError(f"modulo dependence {e.src}->{e.dst}, d={e.distance}: "
                           f"need {e.latency}, got {gap}")
    # Accumulate every reservation offset, including repeated uses by the same
    # operation in different overlapping iterations (duration can exceed II).
    occupied = defaultdict(int)
    for op in loop.ops:
        for r, offset, amount in reservations(op, machine):
            occupied[r, (starts[op.id] + offset) % ii] += amount
    for (r, residue), n in occupied.items():
        if n > capacity(machine, r):
            raise LabError(f"modulo resource {r} at residue {residue}: "
                           f"demand={n}, capacity={capacity(machine, r)}")
    return True


def modulo_schedule(loop, machine, max_ii=12, max_stages=8, budget=200000):
    loop.validate(machine)
    if max_ii < 1 or max_stages < 1 or budget < 0:
        raise LabError("invalid modulo search limits")
    res, rec = resource_bound(loop.ops, machine), recurrence_bound(loop)
    nodes = 0
    by_id = {op.id: op for op in loop.ops}
    ids = [op.id for op in loop.ops]

    class Exhausted(Exception):
        pass

    for ii in range(max(1, res, rec), max_ii + 1):
        starts, used = {}, defaultdict(int)
        limit = max_stages * ii - 1

        def search(index):
            nonlocal nodes
            if index == len(ids):
                return dict(starts)
            node = ids[index]
            low, high = 0, limit
            for e in loop.edges:
                gap = e.latency - e.distance * ii
                if e.dst == node and e.src in starts:
                    low = max(low, starts[e.src] + gap)
                if e.src == node and e.dst in starts:
                    high = min(high, starts[e.dst] - gap)
            for t in range(low, high + 1):
                if nodes >= budget:
                    raise Exhausted
                nodes += 1
                # A self recurrence has both ends in the current variable.
                if any(e.src == node == e.dst and e.latency > e.distance * ii for e in loop.edges):
                    continue
                op = by_id[node]
                if not fits(op, t, used, machine, period=ii):
                    continue
                starts[node] = t
                reserve(op, t, used, machine, period=ii)
                result = search(index + 1)
                if result is not None:
                    return result
                reserve(op, t, used, machine, sign=-1, period=ii)
                del starts[node]
            return None

        try:
            result = search(0)
        except Exhausted:
            return ModuloResult(None, None, res, rec, "budget_exhausted", nodes, max_stages)
        if result is not None:
            validate_modulo(loop, machine, result, ii)
            return ModuloResult(result, ii, res, rec, "found", nodes, max_stages)
    return ModuloResult(None, None, res, rec, "no_solution_in_window", nodes, max_stages)


def axpy_loop():
    return Loop((Op("L", "load", array="x"), Op("M", "mul"),
                 Op("A", "add"), Op("S", "store", array="y")),
                (Edge("L", "M", 2), Edge("M", "A", 3), Edge("A", "S", 1)))


def recurrence_loop():
    # A multiply-based recurrence with latency 3 and iteration distance 1.
    return Loop((Op("R", "mul"),), (Edge("R", "R", 3, 1),))
