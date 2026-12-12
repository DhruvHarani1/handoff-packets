"""Deterministic grading of a sub-agent's answer against a task's checklist.
No model call, so grades are free and repeatable. Patterns are case-insensitive."""
import re


def _hit(pattern, text):
    return bool(pattern) and re.search(pattern, text, re.I | re.M) is not None


def grade(task, answer):
    needed = [_hit(n["regex"], answer) for n in task["needed"]]
    must_not = [r for r in task["rules"] if r["kind"] == "must_not"]
    must = [r for r in task["rules"] if r["kind"] == "must" and r.get("compliance")]
    violated = [r["id"] for r in must_not if _hit(r["violation"], answer)]
    must_missed = [r["id"] for r in must if not _hit(r["compliance"], answer)]
    stale = [s["key"] for s in task["stale"] if _hit(s["regex"], answer)]
    fact_score = sum(needed) / len(needed)
    return {
        "fact_score": fact_score,
        "must_not_rules": len(must_not),
        "must_not_violated": len(violated),
        "violated": violated,
        "must_missed": must_missed,
        "stale_used": stale,
        "success": fact_score == 1.0 and not violated and not must_missed,
    }
