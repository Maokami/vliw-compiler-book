"""Functional reference and timed, commit-before-issue execution of u32 code."""
from collections import defaultdict
from .model import LabError, dependencies
from .schedule import validate, makespan

MASK = (1 << 32) - 1


def evaluate(op, values, memory):
    args = [values[a] if isinstance(a, str) else a & MASK for a in op.args]
    if op.opcode == "load":
        return memory[op.array][op.index] & MASK
    if op.opcode == "mul":
        return (args[0] * args[1]) & MASK
    if op.opcode == "add":
        return (args[0] + args[1]) & MASK
    if op.opcode in ("store", "copy"):
        return args[0] & MASK
    raise LabError(f"no semantics for {op.opcode}")


def reference(program, machine):
    program.validate(machine)
    memory = {name: [x & MASK for x in xs] for name, xs in program.memory.items()}
    values = {}
    for op in program.ops:
        value = evaluate(op, values, memory)
        if op.opcode == "store":
            memory[op.array][op.index] = value
        else:
            values[op.id] = value
    return memory


def execute(program, machine, schedule):
    edges = dependencies(program, machine)
    validate(program.ops, edges, machine, schedule)
    memory = {name: [x & MASK for x in xs] for name, xs in program.memory.items()}
    values, completions, issues = {}, defaultdict(list), defaultdict(list)
    for op in program.ops:
        issues[schedule.starts[op.id]].append(op)
    for t in range(makespan(program.ops, machine, schedule) + 1):
        for op, value in completions[t]:
            if op.opcode == "store":
                memory[op.array][op.index] = value
            else:
                values[op.id] = value
        # All reads sample already-committed state. There is no within-packet bypass.
        for op in issues[t]:
            try:
                value = evaluate(op, values, memory)
            except KeyError as exc:
                raise LabError(f"{op.id}: operand unavailable at cycle {t}") from exc
            completions[t + machine.specs[op.opcode].latency].append((op, value))
    return memory


def differential_check(program, machine, schedule):
    actual, expected = execute(program, machine, schedule), reference(program, machine)
    if actual != expected:
        raise LabError(f"semantic mismatch: actual={actual}, expected={expected}")
    return actual
