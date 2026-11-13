"""The machine contract: latency, issue width and offset resource occupancy.

All intervals are half-open. A result committed at cycle t can be read by an
instruction issued at t. Resource reservations refer to cycles, not completion
events. There is no cache, speculation, forwarding or implicit interlock.
"""
from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional, Tuple, Union


class LabError(ValueError):
    """A model, schedule or execution violates the documented contract."""


@dataclass(frozen=True)
class Use:
    resource: str
    offset: int = 0
    duration: int = 1
    amount: int = 1


@dataclass(frozen=True)
class Spec:
    latency: int
    uses: Tuple[Use, ...]

    @property
    def extent(self):
        return max([self.latency] + [u.offset + u.duration for u in self.uses])


@dataclass(frozen=True)
class Machine:
    specs: Mapping[str, Spec]
    capacities: Mapping[str, int]
    issue_width: int = 4
    banks: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if (type(self.issue_width) is not int or self.issue_width < 1 or
                any(type(c) is not int or c < 1 for c in self.capacities.values())):
            raise LabError("resource capacities and issue width must be positive")
        for name, spec in self.specs.items():
            if type(spec.latency) is not int or spec.latency < 1:
                raise LabError(f"{name}: latency must be positive")
            for u in spec.uses:
                if (any(type(v) is not int for v in (u.offset, u.duration, u.amount)) or
                        u.resource not in self.capacities or u.offset < 0 or
                        u.duration < 1 or not 1 <= u.amount <= self.capacities[u.resource]):
                    raise LabError(f"{name}: invalid reservation {u}")
        if any(bank not in self.capacities for bank in self.banks.values()):
            raise LabError("unknown bank resource")


Operand = Union[str, int]


@dataclass(frozen=True)
class Op:
    id: str
    opcode: str
    args: Tuple[Operand, ...] = ()
    array: Optional[str] = None
    index: Optional[int] = None


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    latency: int
    distance: int = 0
    reason: str = "data"


@dataclass(frozen=True)
class Program:
    ops: Tuple[Op, ...]
    memory: Mapping[str, Tuple[int, ...]] = field(default_factory=dict)

    def validate(self, machine):
        seen = set()
        if any(type(x) is not int for xs in self.memory.values() for x in xs):
            raise LabError("memory elements must be integers")
        arities = {"load": 0, "store": 1, "mul": 2, "add": 2, "copy": 1}
        for op in self.ops:
            if not op.id or op.id in seen or op.opcode not in machine.specs:
                raise LabError(f"invalid/duplicate operation {op.id!r}")
            if op.opcode not in arities or len(op.args) != arities[op.opcode]:
                raise LabError(f"{op.id}: unsupported opcode or wrong operand count")
            if any(isinstance(a, str) and a not in seen for a in op.args):
                raise LabError(f"{op.id}: use before definition or store used as value")
            if any(not isinstance(a, (str, int)) for a in op.args):
                raise LabError(f"{op.id}: unsupported operand")
            if op.opcode in ("load", "store"):
                if (op.array not in self.memory or not isinstance(op.index, int)
                        or not 0 <= op.index < len(self.memory[op.array])):
                    raise LabError(f"{op.id}: invalid memory access")
            seen.add(op.id)
            # Stores have an instruction id, but do not define an SSA value.
            if op.opcode == "store":
                seen.remove(op.id)
        if len({op.id for op in self.ops}) != len(self.ops):
            raise LabError("duplicate instruction id")


def reservations(op, machine):
    """Yield every occupied (resource, relative cycle, amount), including issue."""
    yield "issue", 0, 1
    for use in machine.specs[op.opcode].uses:
        for offset in range(use.offset, use.offset + use.duration):
            yield use.resource, offset, use.amount
    if op.opcode in ("load", "store") and op.array in machine.banks:
        yield machine.banks[op.array], 0, 1


def capacity(machine, resource):
    return machine.issue_width if resource == "issue" else machine.capacities[resource]


def dependencies(program, machine):
    """Exact-address alias analysis for this finite, straight-line IR only.

    WAR uses the producer's full latency conservatively. No alias claim is made
    about arbitrary C pointers or an asynchronous DMA's memory effects.
    """
    program.validate(machine)
    by_id = {op.id: op for op in program.ops}
    edges = {}
    for i, op in enumerate(program.ops):
        for arg in op.args:
            if isinstance(arg, str):
                pred = by_id[arg]
                edges[arg, op.id] = Edge(arg, op.id, machine.specs[pred.opcode].latency)
        if op.opcode not in ("load", "store"):
            continue
        for pred in program.ops[:i]:
            if (pred.opcode in ("load", "store") and pred.array == op.array
                    and pred.index == op.index and "store" in (pred.opcode, op.opcode)):
                edges[pred.id, op.id] = Edge(pred.id, op.id,
                    machine.specs[pred.opcode].latency, reason="memory")
    return tuple(edges.values())


def tiny_machine(shared_memory=False, mul_interval=1):
    if mul_interval < 1:
        raise LabError("multiply issue interval must be positive")
    specs = {
        "load": Spec(2, (Use("LD"),)),
        "mul": Spec(3, (Use("MUL", duration=mul_interval),)),
        "add": Spec(1, (Use("ADD"),)),
        "store": Spec(1, (Use("ST"),)),
        "copy": Spec(1, (Use("ADD"),)),
    }
    return Machine(specs, {r: 1 for r in ("LD", "MUL", "ADD", "ST", "bank0", "bank1")},
                   banks={"x": "bank0", "y": "bank0" if shared_memory else "bank1"})


def axpy(n=8, a=3, b=7):
    if n < 0:
        raise LabError("iteration count must be nonnegative")
    ops = []
    for i in range(n):
        ops.extend((Op(f"L{i}", "load", array="x", index=i),
                    Op(f"M{i}", "mul", (f"L{i}", a)),
                    Op(f"A{i}", "add", (f"M{i}", b)),
                    Op(f"S{i}", "store", (f"A{i}",), "y", i)))
    return Program(tuple(ops), {"x": tuple(range(1, n + 1)), "y": (0,) * n})
