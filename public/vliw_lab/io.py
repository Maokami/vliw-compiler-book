"""Small editable JSON format; source order determines reference semantics."""
import json
from pathlib import Path
from .model import LabError, Machine, Op, Program, Spec, Use
from .schedule import Schedule


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise LabError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)


def load_program(path):
    data = read_json(path)
    return Program(tuple(Op(o["id"], o["opcode"], tuple(o.get("args", ())),
                            o.get("array"), o.get("index")) for o in data["ops"]),
                   {k: tuple(v) for k, v in data.get("memory", {}).items()})


def load_machine(path):
    data = read_json(path)
    specs = {name: Spec(s["latency"], tuple(Use(**u) for u in s["uses"]))
             for name, s in data["specs"].items()}
    return Machine(specs, data["capacities"], data.get("issue_width", 4), data.get("banks", {}))


def load_schedule(path):
    return Schedule(read_json(path)["starts"])


def save_schedule(path, schedule):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"starts": dict(schedule.starts)}, indent=2) + "\n", encoding="utf-8")
