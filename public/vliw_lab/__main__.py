import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from .model import LabError, axpy, dependencies, tiny_machine
from .schedule import compile_program, serial_schedule, format_schedule
from .simulate import differential_check
from .exact import exact_schedule
from .modulo import axpy_loop, recurrence_loop, modulo_schedule
from .registers import live_intervals, peak_pressure, allocate
from .accelerator import (Timeline, tile_tasks, static_schedule, token_schedule,
                          jitter_durations, check_tiles, format_timeline)
from .queues import admission_example, run_queues
from .io import load_program, load_machine, load_schedule, save_schedule
from .report import write_report, program_items, task_items


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return number


def parser():
    p = argparse.ArgumentParser(description="VLIW 학습용 compiler / simulator")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("axpy", "compile"):
        c = sub.add_parser(name, help="finite straight-line scheduling + u32 differential execution")
        if name == "compile":
            c.add_argument("program", help="editable JSON program")
        else:
            c.add_argument("--n", type=nonnegative, default=8)
        c.add_argument("--machine", help="JSON machine model")
        c.add_argument("--algorithm", choices=("list", "serial", "exact"), default="list")
        c.add_argument("--budget", type=nonnegative, default=100000)
        c.add_argument("--shared-memory", action="store_true")
        c.add_argument("--mul-interval", type=positive, default=1)
        c.add_argument("--registers", type=nonnegative)
        c.add_argument("--schedule-input", help="validate/execute an edited schedule instead of scheduling")
        c.add_argument("--save-schedule")
        c.add_argument("--report", help="write standalone offline HTML")
    c = sub.add_parser("modulo", help="bounded periodic scheduling (not SMS)")
    c.add_argument("--kernel", choices=("axpy", "recurrence"), default="axpy")
    c.add_argument("--shared-memory", action="store_true")
    c.add_argument("--mul-interval", type=positive, default=1)
    c.add_argument("--max-ii", type=positive, default=12)
    c.add_argument("--max-stages", type=positive, default=8)
    c.add_argument("--budget", type=nonnegative, default=200000)
    c = sub.add_parser("accelerator", help="DMA/tensor/vector completion and buffer lifetimes")
    c.add_argument("--tiles", type=nonnegative, default=6)
    c.add_argument("--buffers", type=positive, default=2)
    c.add_argument("--shared-dma", action="store_true")
    c.add_argument("--drop-reuse", action="store_true", help="deliberately remove buffer-reuse edges")
    c.add_argument("--mode", choices=("static", "tokens"), default="tokens")
    c.add_argument("--jitter", action="store_true")
    c.add_argument("--seed", type=int, default=7)
    c.add_argument("--report")
    c = sub.add_parser("queues", help="bounded FIFO admission deadlock example")
    c.add_argument("--depth", type=positive, default=1)
    c.add_argument("--producer-first", action="store_true", help="enqueue B0 before its waiting consumer")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command in ("axpy", "compile"):
            p = axpy(args.n) if args.command == "axpy" else load_program(args.program)
            m = load_machine(args.machine) if args.machine else tiny_machine(args.shared_memory, args.mul_interval)
            edges = dependencies(p, m)
            if args.schedule_input:
                s = load_schedule(args.schedule_input)
            elif args.algorithm == "serial":
                s = serial_schedule(p, m)
            elif args.algorithm == "exact":
                result = exact_schedule(p.ops, edges, m, args.budget)
                print(f"search={result.status} lower={result.lower_bound} upper={result.upper_bound} nodes={result.nodes}")
                s = result.schedule
            else:
                s = compile_program(p, m)
            actual = differential_check(p, m, s)
            intervals = live_intervals(p, m, s)
            print(format_schedule(p.ops, m, s))
            print(f"register pressure={peak_pressure(intervals)} (conservative toy intervals)")
            if args.registers is not None:
                print("allocation=" + json.dumps(allocate(intervals, args.registers), sort_keys=True))
            print("semantic check=PASS " + json.dumps(actual))
            if args.save_schedule:
                save_schedule(args.save_schedule, s)
            if args.report:
                write_report(args.report, "VLIW 명령 스케줄", program_items(p, m, s),
                             ["u32 sequential reference와 결과 일치", f"레지스터 압력: {peak_pressure(intervals)}"])
                print("report=" + str(Path(args.report).resolve()))
        elif args.command == "modulo":
            loop = axpy_loop() if args.kernel == "axpy" else recurrence_loop()
            result = modulo_schedule(loop, tiny_machine(args.shared_memory, args.mul_interval),
                                     args.max_ii, args.max_stages, args.budget)
            data = asdict(result)
            data["rate_optimal"] = result.rate_optimal
            print(json.dumps(data, indent=2))
            if result.starts is None:
                return 2
        elif args.command == "accelerator":
            tasks = tile_tasks(args.tiles, args.buffers, args.shared_dma, not args.drop_reuse)
            durations = jitter_durations(tasks, args.seed) if args.jitter else {t.id: t.duration for t in tasks}
            if args.mode == "static":
                timeline = Timeline(static_schedule(tasks).starts, durations)
            else:
                timeline = token_schedule(tasks, durations)
            outputs = check_tiles(tasks, timeline)
            print(format_timeline(tasks, timeline))
            print(f"tile semantic check=PASS ({len(outputs)} tiles)")
            if args.report:
                write_report(args.report, "DMA · Tensor · Vector 파이프라인", task_items(tasks, timeline),
                             [f"완료 시간: {timeline.makespan} cycle", f"buffer 수: {args.buffers}",
                              f"mode: {args.mode}; DMA jitter: {args.jitter}", "2×2 행렬곱 + bias + ReLU 결과 일치"])
                print("report=" + str(Path(args.report).resolve()))
        else:
            commands = admission_example()
            if args.producer_first:
                commands = (commands[2], commands[0], commands[1])
            result = run_queues(commands, args.depth)
            print("\n".join(result.trace))
            print(f"status={result.status} cycles={result.cycles}")
            if result.status == "deadlock":
                return 2
        return 0
    except (LabError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
