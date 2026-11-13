"""Finite scheduling and an independently traversed schedule checker."""
from collections import defaultdict
from dataclasses import dataclass
from typing import Mapping
from .model import LabError, capacity, dependencies, reservations


@dataclass(frozen=True)
class Schedule:
    starts: Mapping[str, int]


def topological(ops, edges):
    ids = [op.id for op in ops]
    if len(set(ids)) != len(ids):
        raise LabError("duplicate operation id")
    preds = {i: set() for i in ids}
    for edge in edges:
        if edge.src not in preds or edge.dst not in preds or edge.distance != 0 or edge.latency < 0:
            raise LabError("invalid finite dependence edge")
        preds[edge.dst].add(edge.src)
    order = []
    done = set()
    while len(order) < len(ids):
        ready = [i for i in ids if i not in done and preds[i] <= done]
        if not ready:
            raise LabError("cyclic finite dependence graph")
        order.extend(ready)
        done.update(ready)
    return order


def heights(ops, edges, machine):
    """Longest dependence latency to the end, including final resource drain."""
    order = topological(ops, edges)
    by_id = {op.id: op for op in ops}
    out = defaultdict(list)
    for e in edges:
        out[e.src].append(e)
    h = {}
    for node in reversed(order):
        h[node] = max([machine.specs[by_id[node].opcode].extent] +
                      [e.latency + h[e.dst] for e in out[node]])
    return h


def fits(op, start, used, machine, period=None):
    delta = defaultdict(int)
    for resource, offset, amount in reservations(op, machine):
        t = start + offset
        key = (resource, t if period is None else t % period)
        delta[key] += amount
    return all(used.get(key, 0) + amount <= capacity(machine, key[0])
               for key, amount in delta.items())


def reserve(op, start, used, machine, sign=1, period=None):
    for resource, offset, amount in reservations(op, machine):
        t = start + offset
        key = (resource, t if period is None else t % period)
        used[key] += sign * amount


def list_schedule(ops, edges, machine, priority=None):
    """Cycle-by-cycle list scheduling; default priority is critical-path height."""
    order = topological(ops, edges)
    h = heights(ops, edges, machine)
    for op in ops:
        if not fits(op, 0, {}, machine):
            raise LabError(f"{op.id}: operation exceeds resource capacity even in isolation")
    rank = {node: i for i, node in enumerate(order)}
    pending = {op.id: op for op in ops}
    preds = defaultdict(list)
    for e in edges:
        preds[e.dst].append(e)
    starts, used = {}, defaultdict(int)
    t = 0
    while pending:
        ready = [op for op in pending.values() if all(
            e.src in starts and starts[e.src] + e.latency <= t for e in preds[op.id])]
        ready.sort(key=priority or (lambda op: (-h[op.id], rank[op.id])))
        for op in ready:
            if fits(op, t, used, machine):
                starts[op.id] = t
                reserve(op, t, used, machine)
                del pending[op.id]
        t += 1
    result = Schedule(starts)
    validate(ops, edges, machine, result)
    return result


def serial_schedule(program, machine):
    """Deliberately conservative teaching baseline: finish before next issue."""
    program.validate(machine)
    starts, t = {}, 0
    for op in program.ops:
        starts[op.id] = t
        t += machine.specs[op.opcode].extent
    return Schedule(starts)


def compile_program(program, machine):
    return list_schedule(program.ops, dependencies(program, machine), machine)


def makespan(ops, machine, schedule):
    return max((schedule.starts[o.id] + machine.specs[o.opcode].extent for o in ops), default=0)


def validate(ops, edges, machine, schedule):
    """Reconstruct all absolute resource occupancies; do not trust the scheduler.

    Checks the supplied graph, not arbitrary source equivalence. Functional
    differential execution lives in simulate.py and has a separate purpose.
    """
    ids = {op.id for op in ops}
    if len(ids) != len(ops) or set(schedule.starts) != ids:
        raise LabError("schedule must contain every operation exactly once")
    if any(type(t) is not int or t < 0 for t in schedule.starts.values()):
        raise LabError("issue cycles must be nonnegative integers")
    for e in edges:
        if e.src not in ids or e.dst not in ids or e.distance != 0 or e.latency < 0:
            raise LabError("invalid finite dependence")
        if schedule.starts[e.dst] < schedule.starts[e.src] + e.latency:
            raise LabError(f"dependence {e.src}->{e.dst}: need gap {e.latency}, "
                           f"got {schedule.starts[e.dst] - schedule.starts[e.src]}")
    occupied = defaultdict(list)
    for op in ops:
        for resource, offset, amount in reservations(op, machine):
            occupied[resource, schedule.starts[op.id] + offset].extend([op.id] * amount)
    for (resource, t), users in sorted(occupied.items()):
        if len(users) > capacity(machine, resource):
            raise LabError(f"resource {resource} at cycle {t}: {users}, "
                           f"capacity={capacity(machine, resource)}")
    return True


def format_schedule(ops, machine, schedule):
    by_cycle = defaultdict(list)
    for op in ops:
        by_cycle[schedule.starts[op.id]].append(f"{op.id}:{op.opcode}")
    lines = [f"makespan={makespan(ops, machine, schedule)} cycles"]
    for t in range(makespan(ops, machine, schedule)):
        lines.append(f"{t:3}: {{ {' ; '.join(by_cycle[t]) or 'nop'} }}")
    return "\n".join(lines)
