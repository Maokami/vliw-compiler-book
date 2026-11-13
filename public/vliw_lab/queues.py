"""Acyclic task dependencies can deadlock under bounded in-order admission.

The producer enqueues one flat stream; each engine has a FIFO of pending
commands plus one running slot. A full FIFO blocks producer admission to ALL
later commands. Engine heads cannot bypass a waiting command.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Tuple
from .model import LabError


@dataclass(frozen=True)
class Command:
    id: str
    engine: str
    deps: Tuple[str, ...] = ()
    duration: int = 1


@dataclass(frozen=True)
class QueueResult:
    status: str
    cycles: int
    completed: Tuple[str, ...]
    trace: Tuple[str, ...]


def admission_example():
    return (Command("A0", "A", ("B0",)), Command("A1", "A"), Command("B0", "B"))


def run_queues(commands, depth=1):
    if depth < 1:
        raise LabError("queue depth must be positive")
    ids = {c.id for c in commands}
    if len(ids) != len(commands) or any(c.duration < 1 or not set(c.deps) <= ids for c in commands):
        raise LabError("invalid command stream")
    queues, running, done, trace = defaultdict(deque), {}, set(), []
    pc = now = 0
    while len(done) < len(commands):
        for engine, (command, end) in list(running.items()):
            if end == now:
                done.add(command.id)
                trace.append(f"{now}: complete {command.id}")
                del running[engine]
        while pc < len(commands):
            command = commands[pc]
            if len(queues[command.engine]) >= depth:
                trace.append(f"{now}: producer blocked at {command.id}: {command.engine} FIFO full")
                break
            queues[command.engine].append(command)
            trace.append(f"{now}: enqueue {command.id}")
            pc += 1
        started = False
        for engine, queue in queues.items():
            if engine not in running and queue and set(queue[0].deps) <= done:
                command = queue.popleft()
                running[engine] = (command, now + command.duration)
                trace.append(f"{now}: start {command.id}")
                started = True
        if len(done) == len(commands):
            break
        if not running:
            for engine, queue in queues.items():
                if queue:
                    trace.append(f"{now}: {engine} head {queue[0].id} waits for {sorted(set(queue[0].deps) - done)}")
            return QueueResult("deadlock", now, tuple(sorted(done)), tuple(trace))
        # A newly freed FIFO may allow the producer to continue in the next
        # cycle, before the next completion. Otherwise jump to the event.
        if started and pc < len(commands):
            now += 1
        else:
            now = min(end for _, end in running.values())
    return QueueResult("completed", now, tuple(sorted(done)), tuple(trace))
