"""Reproduce the custom machines and loops in textbook chapters 5 and 6.

Run from the project root: python3 course/tools/reproduce_scheduling.py
Uses only the toy compiler and Python's standard library.
"""
from dataclasses import replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vliw_lab.exact import exact_schedule
from vliw_lab.model import Edge, Op, Program, Spec, Use, dependencies, tiny_machine
from vliw_lab.modulo import Loop, modulo_schedule
from vliw_lab.schedule import Schedule, list_schedule, makespan, validate


def straight_line(label, program, machine, expected):
    edges = dependencies(program, machine)
    listed = list_schedule(program.ops, edges, machine)
    exact = exact_schedule(program.ops, edges, machine)
    times = (makespan(program.ops, machine, listed), exact.upper_bound)
    assert times == expected and exact.status == "optimal", (label, times, exact)
    print(label, "list/exact =", times, "list starts =", listed.starts)
    return edges


def main():
    machine = tiny_machine()
    wb_specs = {
        name: replace(spec, uses=spec.uses + (Use("WB", offset=spec.latency),))
        if name != "store" else spec
        for name, spec in machine.specs.items()
    }
    wb = replace(machine, specs=wb_specs, capacities={**machine.capacities, "WB": 1})
    program = Program((
        Op("m", "mul", (2, 3)), Op("l0", "load", (), "x", 0),
        Op("l1", "load", (), "x", 1), Op("s0", "store", ("l0",), "y", 0),
        Op("s1", "store", ("l1",), "y", 1), Op("s2", "store", ("m",), "y", 2),
    ), {"x": (1, 2), "y": (0, 0, 0)})
    straight_line("5.3 WB", program, wb, (5, 5))
    assert list_schedule(program.ops, dependencies(program, wb), wb).starts["l1"] == 2

    delayed = Program((
        Op("x", "copy", (1,)), Op("a", "mul", ("x", 2)),
        Op("a1", "add", ("a", 1)), Op("a2", "add", ("a1", 1)),
        Op("sa", "store", ("a2",), "y", 0), Op("b", "mul", (5, 6)),
        Op("sb", "store", ("b",), "y", 1),
    ), {"y": (0, 0)})
    m3 = tiny_machine(mul_interval=3)
    edges = straight_line("5.7 delay", delayed, m3, (9, 8))
    # Reverse both dependency timing and reservation intervals. These operations
    # occupy their unit from offset 0 to extent, so their reverse reservations
    # have the same shape. Reusing this shortcut for arbitrary offsets is invalid.
    extents = {op.id: m3.specs[op.opcode].extent for op in delayed.ops}
    reversed_edges = tuple(
        Edge(e.dst, e.src, e.latency + extents[e.dst] - extents[e.src]) for e in edges
    )
    earliest = {"x": 0, "a": 1, "a1": 4, "a2": 5, "sa": 6, "b": 0, "sb": 3}
    for descending, expected in ((False, 8), (True, 9)):
        reverse = list_schedule(delayed.ops, reversed_edges, m3,
                                priority=lambda op: ((-1 if descending else 1) * earliest[op.id], op.id))
        horizon = makespan(delayed.ops, m3, reverse)
        forward = Schedule({v: horizon - t - extents[v] for v, t in reverse.starts.items()})
        validate(delayed.ops, edges, m3, forward)
        assert makespan(delayed.ops, m3, forward) == expected
        print("5.7 bottom-up", "descending" if descending else "ascending", expected, forward.starts)

    add2 = replace(machine, specs={**machine.specs, "add": Spec(2, (Use("ADD"),))})
    loops = [
        ("6.4", Loop((Op("a", "add"), Op("b", "add")),
                     (Edge("a", "b", 2), Edge("b", "a", 0, 1))), add2,
         {"a": 0, "b": 2}),
        ("6.5", Loop((Op("X", "add"), Op("M", "mul"), Op("A", "add")),
                     (Edge("M", "A", 3), Edge("A", "M", 0, 1))), machine,
         {"X": 0, "M": 1, "A": 4}),
    ]
    for label, loop, model, expected in loops:
        result = modulo_schedule(loop, model)
        assert result.ii == 3 and result.starts == expected, (label, result)
        print(label, "ResMII/RecMII/II =", result.res_mii, result.rec_mii, result.ii,
              "starts =", result.starts)


if __name__ == "__main__":
    main()
