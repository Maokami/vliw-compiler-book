"""참고 해설. 가능하면 먼저 answers.py를 작성하세요."""
from collections import defaultdict
from vliw_lab.model import capacity, reservations


def raw_edges(program):
    return {(arg, op.id) for op in program.ops for arg in op.args if isinstance(arg, str)}


def ready_at(ops, edges, starts, now):
    result = set()
    for op in ops:
        if op.id in starts:
            continue
        incoming = [edge for edge in edges if edge.dst == op.id]
        if all(e.src in starts and starts[e.src] + e.latency <= now for e in incoming):
            result.add(op.id)
    return result


def dependence_ok(edges, starts, ii):
    return all(starts[e.dst] + e.distance * ii >= starts[e.src] + e.latency for e in edges)


def pressure(intervals):
    changes = defaultdict(int)
    for interval in intervals:
        changes[interval.start] += 1
        changes[interval.end] -= 1
    current = peak = 0
    for time in sorted(changes):
        current += changes[time]
        peak = max(peak, current)
    return peak


def reuse_edges(tiles, buffers):
    return {(f'T{k-buffers}', f'L{k}') for k in range(buffers, tiles)} | {
        (f'S{k-buffers}', f'T{k}') for k in range(buffers, tiles)}


def admission_order(commands):
    # A dependence-topological producer order is sufficient for this example.
    # It does not optimize arbitrary machines' performance.
    remaining, ordered = list(commands), []
    while remaining:
        ready = next(c for c in remaining if set(c.deps) <= set(ordered))
        ordered.append(ready.id)
        remaining.remove(ready)
    return ordered


def resource_bound(ops, machine):
    demand = defaultdict(int)
    for op in ops:
        for resource, _, amount in reservations(op, machine):
            demand[resource] += amount
    return max(((count + capacity(machine, resource) - 1) // capacity(machine, resource)
                for resource, count in demand.items()), default=0)
