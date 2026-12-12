"""Offline eval: what reaches the sub-agent, with no model calls.

For each task and each no-model handoff method it measures:
- tokens the sub-agent would read
- needed-fact recall: share of the facts the answer needs that are in the handoff
- must-not rule retention: share of planted must-not rules that are in the handoff
- stale facts: old values that were later corrected but still appear
  (for the full history this is expected, since the correction is there too)

Run: python eval/offline.py
"""
import argparse
import re
import csv
import statistics as st

from common import RESULTS, load_tasks, norm

from handoff import builders
from handoff.tokens import tokenizer_name

METHODS = ["full", "last_n", "extractive", "packet"]


MARKED = re.compile(r"\b(not|outdated|actually|correct\w*|drop|instead|moved|update|rename\w*|no longer)\b", re.I)


def stale_leaked(text, stale):
    """An old value leaks when it appears in a sentence that does not also
    mark it as old (a correction sentence like "X, not Y" is fine)."""
    pat = re.compile(stale.get("offline_regex") or r"\b" + re.escape(stale["key"]) + r"\b", re.I)
    for sent in re.split(r"(?<=[.!?])\s+|\n", text):
        if pat.search(sent) and not MARKED.search(sent):
            return True
    return False


def measure(task, h):
    text = norm(h.text)
    needed = task["needed"]
    nt = [r for r in task["rules"] if r["kind"] == "must_not"]
    return {
        "task": task["id"],
        "implicit_rule": task["implicit_rule"],
        "method": h.method,
        "tokens": h.tokens,
        "need_recall": sum(norm(n["key"]) in text for n in needed) / len(needed),
        "must_not_kept": sum(norm(r["anchor"]) in text for r in nt) / len(nt),
        # packet only: was the rule put in the MUST NOT section, not just somewhere?
        "must_not_flagged": (sum(any(norm(r["anchor"]) in norm(x.text) for x in h.packet.must_not) for r in nt) / len(nt)) if h.packet else "",
        "stale_present": sum(stale_leaked(h.text, s) for s in task["stale"]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=400, help="fact token budget for the packet")
    args = ap.parse_args()
    tasks = load_tasks()
    rows = []
    for t in tasks:
        hs = {m: builders.OFFLINE[m](t["history"], t["subtask"], fact_budget=args.budget) for m in ["full", "last_n", "packet"]}
        hs["extractive"] = builders.extractive(t["history"], t["subtask"], budget=hs["packet"].tokens)
        for m in METHODS:
            rows.append(measure(t, hs[m]))

    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "offline_rows.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    full_tok = {r["task"]: r["tokens"] for r in rows if r["method"] == "full"}
    lines = [
        f"# Offline results ({len(tasks)} tasks, tokenizer: {tokenizer_name()}, packet fact budget {args.budget})",
        "",
        "What reaches the sub-agent, measured without any model call.",
        "",
        "| Method | Mean tokens | Share of full | Needed facts present | Must-not rules present | Present, implied rules only | Flagged as must-not (explicit / implied) | Old values present unmarked |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in METHODS:
        rs = [r for r in rows if r["method"] == m]
        imp = [r for r in rs if r["implicit_rule"]]
        share = st.mean(r["tokens"] / full_tok[r["task"]] for r in rs)
        lines.append(
            f"| {m} | {st.mean(r['tokens'] for r in rs):,.0f} | {share:.0%} | {st.mean(r['need_recall'] for r in rs):.0%} | "
            f"{st.mean(r['must_not_kept'] for r in rs):.0%} | {st.mean(r['must_not_kept'] for r in imp):.0%} | "
            + (f"{st.mean(r['must_not_flagged'] for r in rs if not r['implicit_rule']):.0%} / {st.mean(r['must_not_flagged'] for r in imp):.0%} | " if m == 'packet' else "n/a | ")
            + f"{sum(r['stale_present'] for r in rs)} of {sum(len(t['stale']) for t in tasks)} |"
        )
    misses = [r for r in rows if r["method"] == "packet" and (r["need_recall"] < 1 or r["must_not_flagged"] < 1 or r["stale_present"])]
    lines += ["", f"Packet misses ({len(misses)} tasks):", ""]
    for r in misses:
        lines.append(f"- {r['task']}: facts {r['need_recall']:.0%}, must-not flagged {r['must_not_flagged']:.0%}, old values {r['stale_present']}")
    out = "\n".join(lines) + "\n"
    (RESULTS / "offline.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
