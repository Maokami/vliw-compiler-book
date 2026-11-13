"""Conservative interval register allocation; no spills or rotating registers.

Reserve a destination at producer issue, including its pending write. A value
is live through its last consumer's issue cycle. This intentionally forbids
same-cycle read/reuse tricks and is documented as a toy register contract.
"""
from dataclasses import dataclass
from .model import LabError, dependencies
from .schedule import validate


@dataclass(frozen=True)
class Interval:
    value: str
    start: int
    end: int


def live_intervals(program, machine, schedule):
    validate(program.ops, dependencies(program, machine), machine, schedule)
    intervals = []
    for op in program.ops:
        if op.opcode == "store":
            continue
        last_use = max((schedule.starts[user.id] for user in program.ops if op.id in user.args),
                       default=schedule.starts[op.id])
        end = max(last_use, schedule.starts[op.id] + machine.specs[op.opcode].latency) + 1
        intervals.append(Interval(op.id, schedule.starts[op.id], end))
    return tuple(intervals)


def peak_pressure(intervals):
    changes = {}
    for i in intervals:
        if i.start >= i.end:
            raise LabError("empty or reversed live interval")
        changes[i.start] = changes.get(i.start, 0) + 1
        changes[i.end] = changes.get(i.end, 0) - 1
    live = peak = 0
    for t in sorted(changes):
        live += changes[t]
        peak = max(peak, live)
    return peak


def allocate(intervals, count):
    if count < 0:
        raise LabError("register budget must be nonnegative")
    active, assignment = [], {}
    for interval in sorted(intervals, key=lambda x: (x.start, x.value)):
        active = [(end, reg) for end, reg in active if end > interval.start]
        used = {reg for _, reg in active}
        reg = next((r for r in range(count) if r not in used), None)
        if reg is None:
            raise LabError(f"register pressure at cycle {interval.start}: "
                           f"need at least {len(active) + 1}, have {count}; no spill insertion in toy")
        assignment[interval.value] = reg
        active.append((interval.end, reg))
    validate_allocation(intervals, assignment, count)
    return assignment


def validate_allocation(intervals, assignment, count):
    if set(assignment) != {i.value for i in intervals}:
        raise LabError("register assignment must cover all values")
    if any(type(r) is not int or not 0 <= r < count for r in assignment.values()):
        raise LabError("invalid physical register")
    for n, a in enumerate(intervals):
        for b in intervals[n + 1:]:
            if (assignment[a.value] == assignment[b.value] and
                    max(a.start, b.start) < min(a.end, b.end)):
                raise LabError(f"register overlap: {a.value}, {b.value}")
    return True
