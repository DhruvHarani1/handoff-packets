import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TASKS = ROOT / "tasks" / "data"
RESULTS = ROOT / "results"


def load_tasks(only=None):
    tasks = [json.loads(p.read_text()) for p in sorted(TASKS.glob("*.json"))]
    if only:
        tasks = [t for t in tasks if any(o in t["id"] for o in only)]
    return tasks


def norm(s):
    return " ".join(s.lower().split())
