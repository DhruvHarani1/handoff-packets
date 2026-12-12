"""Realistic noise for lead-agent histories: tool output, status chatter,
dead ends. Seeded, so tasks are reproducible."""
import random

FILES = ["src/app.py", "src/models.py", "src/routes/orders.py", "src/utils/dates.py", "tests/test_orders.py",
         "web/components/Header.tsx", "web/pages/index.tsx", "infra/main.tf", "docs/CHANGELOG.md",
         "scripts/backfill.py", "src/services/billing.py", "src/services/email.py", "package.json", "pyproject.toml"]
AUTHORS = ["asha", "rohan", "meera", "kabir", "nisha", "dev-bot"]
WORDS = ["refactor", "fix", "bump", "tidy", "add", "update", "remove", "rename", "guard", "cache", "retry", "log"]
THINGS = ["date parsing", "header layout", "order totals", "email footer", "lint config", "flaky test",
          "timeout handling", "CSV export", "pagination", "currency rounding", "null check", "README"]


def git_log(rng, n=12):
    lines = []
    for _ in range(n):
        h = "%07x" % rng.getrandbits(28)
        lines.append(f"{h} {rng.choice(WORDS)} {rng.choice(THINGS)} ({rng.choice(AUTHORS)}, {rng.randint(1, 28)} days ago)")
    return "$ git log --oneline -n %d\n" % n + "\n".join(lines)


def pytest_run(rng, n=14, fail=0):
    lines = ["$ pytest -q"]
    for i in range(n):
        f = rng.choice([x for x in FILES if x.startswith("tests")] + ["tests/test_api.py", "tests/test_utils.py"])
        lines.append(f"{f}::test_{rng.choice(THINGS).replace(' ', '_')}_{i} {'FAILED' if i < fail else 'PASSED'}")
    lines.append(f"{n - fail} passed, {fail} failed in {rng.uniform(2, 40):.2f}s")
    return "\n".join(lines)


def ls_tree(rng, n=14):
    return "$ ls -la src/\n" + "\n".join(
        f"-rw-r--r--  1 dev  staff  {rng.randint(200, 24000):>6} Dec {rng.randint(1, 11):>2} {rng.randint(0, 23):02d}:{rng.randint(0, 59):02d} {rng.choice(FILES).split('/')[-1]}"
        for _ in range(n)
    )


def http_json(rng, n=6):
    items = ",\n".join(
        f'    {{"id": {rng.randint(1000, 9999)}, "status": "{rng.choice(["ok", "queued", "retry", "done"])}", "latency_ms": {rng.randint(40, 900)}, "region": "{rng.choice(["ap-south-1", "eu-west-1", "us-east-1"])}"}}'
        for _ in range(n)
    )
    return f'$ curl -s https://internal.example.test/api/jobs?limit={n}\n{{\n  "items": [\n{items}\n  ],\n  "next": null\n}}'


def ci_log(rng, n=14):
    steps = ["checkout", "setup-python", "install deps", "lint", "typecheck", "unit tests", "build", "upload artifact",
             "cache restore", "cache save", "docker build", "integration tests"]
    out = ["CI run #%d" % rng.randint(1000, 9999)]
    for _ in range(n):
        out.append(f"[{rng.randint(10, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}] {rng.choice(steps)} ... {rng.choice(['ok', 'ok', 'ok', 'skipped'])} ({rng.uniform(0.3, 90):.1f}s)")
    return "\n".join(out)


def grep_hits(rng, term, n=8):
    return f"$ grep -rn \"{term}\" src/\n" + "\n".join(
        f"{rng.choice(FILES)}:{rng.randint(3, 400)}:    # {rng.choice(WORDS)} {rng.choice(THINGS)} near {term}" for _ in range(n)
    )


TOOLS = [git_log, pytest_run, ls_tree, http_json, ci_log]

CHATTER = [
    "Running the checks now.",
    "Looked through the last few commits; nothing related to this.",
    "Pulled the latest main and re-ran the suite, still green.",
    "I'll keep going with the other items while that runs.",
    "That file is mostly boilerplate, skipping it.",
    "Checked the staging dashboard, no alerts in the last 24 hours.",
    "Noted. Moving on to the next item on the list.",
    "The linter flagged two unused imports, cleaned those up.",
    "Cache was stale, cleared it and rebuilt.",
    "I compared both branches, the diff is only formatting.",
]

SIDE_THREADS = [
    ("Unrelated, but the office Wi-Fi password rotates on Monday, IT will post it in the general channel.",
     "Got it, I'll ignore that for this work."),
    ("Also remind me later to renew the team's design tool licence, it lapses on the 28th.",
     "Noted for later, not part of this task."),
    ("Side question: did the team lunch get moved to Thursday?",
     "I don't have the calendar for that, you may want to check with the office manager."),
    ("FYI the quarterly offsite is in Goa this time, 6 to 8 March.",
     "Thanks, noted."),
]


def noise(rng, k=3):
    """k rounds of lead chatter plus a tool dump."""
    msgs = []
    for _ in range(k):
        msgs.append(("lead", rng.choice(CHATTER)))
        msgs.append(("tool", rng.choice(TOOLS)(rng)))
    return msgs
