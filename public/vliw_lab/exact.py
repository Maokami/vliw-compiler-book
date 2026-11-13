"""Exhaustive finite scheduling for tiny DAGs with explicit search budgets.

This is a finite-domain CSP implemented with enumeration, not a scalable SMT or
CP-SAT implementation. 'optimal' means all smaller makespans were ruled out in
THIS machine model. Budget exhaustion always returns a checked incumbent.
"""
from collections import defaultdict
from dataclasses import dataclass
from .model import capacity, reservations, LabError
from .schedule import (Schedule, fits, reserve, topological, heights,
                       list_schedule, makespan, validate)


@dataclass(frozen=True)
class ExactResult:
    schedule: Schedule
    status: str
    lower_bound: int
    upper_bound: int
    nodes: int


def resource_bound(ops, machine):
    demand = defaultdict(int)
    for op in ops:
        for resource, _, amount in reservations(op, machine):
            demand[resource] += amount
    return max(((n + capacity(machine, r) - 1) // capacity(machine, r)
                for r, n in demand.items()), default=0)


def lower_bound(ops, edges, machine):
    return max(resource_bound(ops, machine), max(heights(ops, edges, machine).values(), default=0))


def exact_schedule(ops, edges, machine, budget=100000):
    if budget < 0:
        raise LabError("search budget must be nonnegative")
    incumbent = list_schedule(ops, edges, machine)
    upper = makespan(ops, machine, incumbent)
    lower = lower_bound(ops, edges, machine)
    order = topological(ops, edges)
    by_id = {op.id: op for op in ops}
    remaining = heights(ops, edges, machine)
    preds = defaultdict(list)
    for e in edges:
        preds[e.dst].append(e)
    nodes = 0

    class Exhausted(Exception):
        pass

    # No search at the incumbent horizon is needed: it is already feasible.
    for horizon in range(lower, upper):
        starts, used = {}, defaultdict(int)

        def search(index):
            nonlocal nodes
            if index == len(order):
                return Schedule(dict(starts))
            node = order[index]
            op = by_id[node]
            release = max((starts[e.src] + e.latency for e in preds[node]), default=0)
            latest = horizon - remaining[node]
            for t in range(release, latest + 1):
                if nodes >= budget:
                    raise Exhausted
                nodes += 1
                if not fits(op, t, used, machine):
                    continue
                starts[node] = t
                reserve(op, t, used, machine)
                answer = search(index + 1)
                if answer is not None:
                    return answer
                reserve(op, t, used, machine, sign=-1)
                del starts[node]
            return None

        try:
            answer = search(0)
        except Exhausted:
            return ExactResult(incumbent, "budget_exhausted", horizon, upper, nodes)
        if answer is not None:
            validate(ops, edges, machine, answer)
            return ExactResult(answer, "optimal", horizon, horizon, nodes)
    return ExactResult(incumbent, "optimal", upper, upper, nodes)
