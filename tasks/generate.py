"""Write the 30 task files to tasks/data/. Run: python tasks/generate.py"""
import json
import pathlib
import random
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from scenarios import SCENARIOS  # noqa: E402

OUT = pathlib.Path(__file__).parent / "data"


def check(task):
    """Every key and anchor must really be in the history, or the task is broken."""
    text = "\n".join(m["text"] for m in task["history"])
    for n in task["needed"] + task["stale"]:
        assert n["key"] in text, (task["id"], n["key"])
    for r in task["rules"]:
        assert r["anchor"] in text, (task["id"], r["anchor"])
        for k in ("violation", "compliance"):
            if r[k]:
                re.compile(r[k])


def main():
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for s_i, scen in enumerate(SCENARIOS):
        for v in range(3):
            rng = random.Random(1000 * s_i + v)
            t = scen(v, rng)
            t["id"] = f"t{s_i + 1:02d}{'abc'[v]}-{scen.__name__}"
            t["scenario"] = scen.__name__
            t["implicit_rule"] = v == 2
            for i, r in enumerate(t["rules"]):
                r["id"] = f"rule{i + 1}"
            for i, x in enumerate(t["needed"]):
                x["id"] = f"need{i + 1}"
            check(t)
            (OUT / f"{t['id']}.json").write_text(json.dumps(t, ensure_ascii=False, indent=1))
            n += 1
    print(f"wrote {n} tasks to {OUT}")


if __name__ == "__main__":
    main()
