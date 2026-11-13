"""Tile-level DMA/tensor/vector execution with explicit completion dependencies.

This is an independent engine model, NOT a VLIW encoding. Resources are held
for the whole task, buffers are conservatively borrowed until completion, and
tokens mean completed writes visible to all engines. No bounded command queue
is modeled here; queues.py isolates that separate progress problem.
"""
from collections import defaultdict
from dataclasses import dataclass
import random
from typing import Mapping, Tuple
from .model import LabError


@dataclass(frozen=True)
class Access:
    buffer: str
    mode: str  # 'r', 'w', or 'rw'


@dataclass(frozen=True)
class Task:
    id: str
    kind: str
    tile: int
    duration: int
    engine: str
    deps: Tuple[str, ...]
    accesses: Tuple[Access, ...]


@dataclass(frozen=True)
class Timeline:
    starts: Mapping[str, int]
    durations: Mapping[str, int]

    def end(self, task_id):
        return self.starts[task_id] + self.durations[task_id]

    @property
    def makespan(self):
        return max((self.end(t) for t in self.starts), default=0)


def tile_tasks(tiles=6, buffers=2, shared_dma=False, reuse_edges=True):
    if tiles < 0 or buffers < 1:
        raise LabError("tiles >= 0 and buffers >= 1 required")
    tasks = []
    for k in range(tiles):
        x, y = f"x{k % buffers}", f"y{k % buffers}"
        in_free = (f"T{k-buffers}",) if reuse_edges and k >= buffers else ()
        out_free = (f"S{k-buffers}",) if reuse_edges and k >= buffers else ()
        tasks.extend((
            Task(f"L{k}", "L", k, 4, "DMA" if shared_dma else "LOAD", in_free, (Access(x, "w"),)),
            Task(f"T{k}", "T", k, 6, "TENSOR", (f"L{k}",) + out_free, (Access(x, "r"), Access(y, "w"))),
            Task(f"V{k}", "V", k, 2, "VECTOR", (f"T{k}",), (Access(y, "rw"),)),
            Task(f"S{k}", "S", k, 3, "DMA" if shared_dma else "STORE", (f"V{k}",), (Access(y, "r"),)),
        ))
    return tuple(tasks)


def validate_tasks(tasks):
    ids = {t.id for t in tasks}
    if len(ids) != len(tasks):
        raise LabError("duplicate task id")
    for task in tasks:
        if task.duration < 1 or task.kind not in ("L", "T", "V", "S"):
            raise LabError(f"invalid task {task.id}")
        if any(dep not in ids for dep in task.deps):
            raise LabError(f"{task.id}: unknown completion token")
        if any(a.mode not in ("r", "w", "rw") for a in task.accesses):
            raise LabError("invalid buffer access mode")


def token_schedule(tasks, durations=None):
    """Event-driven executor: admit ready tasks only after actual completions.

    It never uses a future task duration to decide readiness. Candidate order
    is the stable source order. Completion events advance simulated time.
    """
    validate_tasks(tasks)
    actual = {t.id: t.duration for t in tasks} if durations is None else dict(durations)
    if set(actual) != {t.id for t in tasks} or any(type(d) is not int or d < 1 for d in actual.values()):
        raise LabError("every task needs a positive integer duration")
    pending, running, done, starts = list(tasks), {}, set(), {}
    now = 0
    while pending or running:
        for engine, (task_id, end) in list(running.items()):
            if end <= now:
                done.add(task_id)
                del running[engine]
        for task in list(pending):
            if task.engine not in running and set(task.deps) <= done:
                starts[task.id] = now
                running[task.engine] = (task.id, now + actual[task.id])
                pending.remove(task)
        if running:
            now = min(end for _, end in running.values())
        elif pending:
            waits = {t.id: sorted(set(t.deps) - done) for t in pending}
            raise LabError(f"dependency deadlock: {waits}")
    return Timeline(starts, actual)


def static_schedule(tasks):
    """Offline plan made with nominal durations; no runtime adaptation implied."""
    return token_schedule(tasks)


def jitter_durations(tasks, seed=7):
    rng = random.Random(seed)
    return {t.id: t.duration + (rng.randint(0, 7) if t.kind in ("L", "S") else 0) for t in tasks}


def conflicting_accesses(a, b):
    return [(x.buffer, x.mode, y.mode) for x in a.accesses for y in b.accesses
            if x.buffer == y.buffer and ("w" in x.mode or "w" in y.mode)]


def validate_timeline(tasks, timeline):
    validate_tasks(tasks)
    ids = {t.id for t in tasks}
    if set(timeline.starts) != ids or set(timeline.durations) != ids:
        raise LabError("timeline must cover every task")
    if any(type(t) is not int or t < 0 for t in timeline.starts.values()):
        raise LabError("invalid task start time")
    if any(type(d) is not int or d < 1 for d in timeline.durations.values()):
        raise LabError("invalid task duration")
    for task in tasks:
        for dep in task.deps:
            if timeline.end(dep) > timeline.starts[task.id]:
                raise LabError(f"completion token {dep}->{task.id}: "
                               f"done={timeline.end(dep)}, start={timeline.starts[task.id]}")
    for i, a in enumerate(tasks):
        for b in tasks[i + 1:]:
            overlaps = max(timeline.starts[a.id], timeline.starts[b.id]) < min(timeline.end(a.id), timeline.end(b.id))
            if not overlaps:
                continue
            if a.engine == b.engine:
                raise LabError(f"engine conflict {a.engine}: {a.id}, {b.id}")
            conflicts = conflicting_accesses(a, b)
            if conflicts:
                raise LabError(f"buffer lifetime conflict {a.id}, {b.id}: {conflicts}")
    return True


def _input(tile):
    return ((tile + 1, -tile - 2), (tile + 3, tile - 1))


WEIGHTS = ((2, 1), (1, 3))


def _matmul(x):
    return tuple(tuple(sum(x[i][k] * WEIGHTS[k][j] for k in range(2)) for j in range(2)) for i in range(2))


def _epilogue(x):
    return tuple(tuple(max(0, v + 1) for v in row) for row in x)


def reference_tiles(tiles):
    # Closed form independently derived from X(k) @ [[2,1],[1,3]], +1, ReLU.
    return {k: ((k + 1, 0), (3 * k + 6, 4 * k + 1)) for k in range(tiles)}


def execute_tiles(tasks, timeline):
    """Capture operands at issue, commit outputs at completion.

    The checker additionally protects reads for the full task duration. Tags
    catch a stale tile even when there is no simultaneous access conflict.
    """
    validate_timeline(tasks, timeline)
    starts, completions = defaultdict(list), defaultdict(list)
    for task in tasks:
        starts[timeline.starts[task.id]].append(task)
    memory, output = {}, {}
    times = sorted(set(timeline.starts.values()) | {timeline.end(t.id) for t in tasks})
    for now in times:
        for task, destination, value in completions[now]:
            if task.kind == "S":
                output[task.tile] = value
            else:
                memory[destination] = (task.tile, value)
        for task in starts[now]:
            if task.kind == "L":
                value = _input(task.tile)
                destination = task.accesses[0].buffer
            else:
                source = next(a.buffer for a in task.accesses if "r" in a.mode)
                if source not in memory or memory[source][0] != task.tile:
                    raise LabError(f"{task.id}: stale/unavailable tile in {source}")
                value = memory[source][1]
                if task.kind == "T":
                    value = _matmul(value)
                elif task.kind == "V":
                    value = _epilogue(value)
                destination = next((a.buffer for a in task.accesses if "w" in a.mode), None)
            completions[timeline.end(task.id)].append((task, destination, value))
    return output


def check_tiles(tasks, timeline):
    actual = execute_tiles(tasks, timeline)
    tiles = max((t.tile for t in tasks), default=-1) + 1
    expected = reference_tiles(tiles)
    if actual != expected:
        raise LabError(f"tile output mismatch: {actual} != {expected}")
    return actual


def format_timeline(tasks, timeline):
    lines = [f"makespan={timeline.makespan} cycles"]
    for t in sorted(tasks, key=lambda t: (timeline.starts[t.id], t.id)):
        lines.append(f"{t.id:4} {t.engine:6} [{timeline.starts[t.id]:3},{timeline.end(t.id):3}) "
                     f"after={','.join(t.deps) or '-'}")
    return "\n".join(lines)
