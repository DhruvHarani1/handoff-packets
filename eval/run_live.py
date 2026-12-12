"""Live eval: a real sub-agent does each sub-task from each kind of handoff.

For every task and method it builds the handoff (some methods spend a model
call on that), runs the sub-agent (with fetch() for packet methods), grades the
answer with the task's checklist, and logs the provider's own token counts.

Results are appended to results/live/<run>/rows.jsonl as they come, so a run
can stop and resume (--run NAME again skips what is done).

  export GEMINI_API_KEY=...
  python eval/run_live.py --provider gemini --model gemini-3.5-flash-lite --run run1
  python eval/run_live.py --report --run run1
"""
import argparse
import json
import os
import statistics as st
import time

from common import RESULTS, load_tasks
from grade import grade

from handoff import builders
from handoff.llm import make
from handoff.store import FactStore

METHODS = ["full", "last_n", "summary", "pact", "packet", "packet_llm"]

SUB_SYS = (
    "You are a helper agent. A lead agent has handed you one sub-task, with some context. "
    "Do the sub-task and reply with the finished deliverable only. "
    "Follow every rule, limit and instruction in the context exactly."
)
MAX_FETCH = 3


def run_subagent(llm, handoff, history):
    store = FactStore(history)
    msgs = [{"role": "user", "content": handoff.text}]
    tin = tout = calls = 0
    for _ in range(MAX_FETCH + 1):
        r = llm.chat(SUB_SYS, msgs, max_tokens=1200)
        tin, tout, calls = tin + r.tokens_in, tout + r.tokens_out, calls + 1
        ids = FactStore.requested_ids(r.text) if handoff.fetch_enabled else []
        rest = "\n".join(l for l in r.text.splitlines() if l.strip() and not l.strip().startswith("FETCH:"))
        if not ids or rest.strip() or len(store.calls) >= MAX_FETCH:
            return r.text, tin, tout, calls, store.calls
        got = "\n\n".join(store.fetch(i) for i in ids[:MAX_FETCH])
        msgs += [{"role": "assistant", "content": r.text}, {"role": "user", "content": f"{got}\n\nNow do the sub-task."}]
    return r.text, tin, tout, calls, store.calls


def run(args):
    llm = make(args.provider, args.model)
    out = RESULTS / "live" / args.run
    out.mkdir(parents=True, exist_ok=True)
    rows_path = out / "rows.jsonl"
    done = set()
    if rows_path.exists():
        for line in rows_path.read_text().splitlines():
            d = json.loads(line)
            done.add((d["task"], d["method"]))
    (out / "config.json").write_text(json.dumps({"provider": args.provider, "model": getattr(llm, "model", ""), "methods": args.methods}, indent=1))
    tasks = load_tasks(args.only)
    for t in tasks:
        for m in args.methods:
            if (t["id"], m) in done:
                continue
            fn = builders.ALL[m]
            h = fn(t["history"], t["subtask"], llm=llm)
            if h.build_in:
                time.sleep(args.pause)
            ans, sin, sout, calls, fetched = run_subagent(llm, h, t["history"])
            g = grade(t, ans)
            row = {
                "task": t["id"], "scenario": t["scenario"], "implicit_rule": t["implicit_rule"], "method": m,
                "build_in": h.build_in, "build_out": h.build_out, "sub_in": sin, "sub_out": sout,
                "total": h.build_in + h.build_out + sin + sout, "sub_calls": calls, "fetched": fetched,
                "packet_parsed": h.meta.get("parsed", None), **g, "answer": ans, "handoff": h.text,
            }
            with open(rows_path, "a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{t['id']:<28} {m:<11} total={row['total']:>6} facts={g['fact_score']:.2f} "
                  f"violated={g['must_not_violated']} ok={g['success']}", flush=True)
            time.sleep(args.pause)


def regrade(args):
    """Re-score stored answers with the current task files (no model calls).
    Used when a grading pattern was too strict, e.g. String(length=32)."""
    out = RESULTS / "live" / args.run
    tasks = {t["id"]: t for t in load_tasks()}
    rows = [json.loads(l) for l in (out / "rows.jsonl").read_text().splitlines()]
    for r in rows:
        r.update(grade(tasks[r["task"]], r["answer"]))
    (out / "rows.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"regraded {len(rows)} rows")


def report(args):
    out = RESULTS / "live" / args.run
    rows = [json.loads(l) for l in (out / "rows.jsonl").read_text().splitlines()]
    cfg = json.loads((out / "config.json").read_text())
    tasks = sorted({r["task"] for r in rows})
    by = {(r["task"], r["method"]): r for r in rows}
    methods = [m for m in METHODS if any(r["method"] == m for r in rows)]
    # compare only tasks that every method finished
    common = [t for t in tasks if all((t, m) in by for m in methods)]
    lines = [
        f"# Live results: {cfg['provider']} {cfg['model']}, {len(common)} tasks, 1 run each",
        "",
        "Tokens are the provider's own counts. Total = building the handoff + every sub-agent call (fetches included).",
        "",
        "| Method | Sub-agent input tokens | Total tokens | Total vs full | Task success | Needed facts in answer | Must-not rules kept | Must-not kept, implied rules | Old values used |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    full_total = {t: by[(t, "full")]["total"] for t in common} if "full" in methods else None
    for m in methods:
        rs = [by[(t, m)] for t in common]
        imp = [r for r in rs if r["implicit_rule"]]
        kept = 1 - sum(r["must_not_violated"] for r in rs) / sum(r["must_not_rules"] for r in rs)
        kept_imp = 1 - sum(r["must_not_violated"] for r in imp) / max(1, sum(r["must_not_rules"] for r in imp))
        vs = f"{st.mean(r['total'] / full_total[r['task']] for r in rs):.0%}" if full_total else "-"
        lines.append(
            f"| {m} | {st.mean(r['sub_in'] for r in rs):,.0f} | {st.mean(r['total'] for r in rs):,.0f} | {vs} | "
            f"{sum(r['success'] for r in rs)}/{len(rs)} ({st.mean(r['success'] for r in rs):.0%}) | {st.mean(r['fact_score'] for r in rs):.0%} | "
            f"{kept:.0%} | {kept_imp:.0%} | {sum(len(r['stale_used']) for r in rs)} |"
        )
    fetches = sum(len(by[(t, m)]["fetched"]) for t in common for m in methods if m.startswith("packet"))
    parsed = [by[(t, "packet_llm")]["packet_parsed"] for t in common if (t, "packet_llm") in by]
    lines += ["", f"Fetch calls made by packet sub-agents: {fetches}."]
    if parsed:
        lines.append(f"LLM-built packets that parsed as JSON: {sum(bool(p) for p in parsed)}/{len(parsed)}.")
    lines += ["", "Rule breaks by method:", ""]
    for m in methods:
        bad = [f"{t} ({','.join(by[(t, m)]['violated'])})" for t in common if by[(t, m)]["violated"]]
        lines.append(f"- {m}: {', '.join(bad) if bad else 'none'}")
    text = "\n".join(lines) + "\n"
    (out / "report.md").write_text(text)
    print(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="gemini")
    ap.add_argument("--model", default=None)
    ap.add_argument("--run", default="run1")
    ap.add_argument("--methods", nargs="+", default=METHODS)
    ap.add_argument("--only", nargs="*", help="task id substrings")
    ap.add_argument("--pause", type=float, default=float(os.environ.get("EVAL_PAUSE_S", 4)))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--regrade", action="store_true")
    a = ap.parse_args()
    if a.regrade:
        regrade(a)
    report(a) if (a.report or a.regrade) else run(a)
