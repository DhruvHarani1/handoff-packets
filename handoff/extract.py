"""Heuristic (no-LLM) packet builder.

This is the cheap, offline way to build a packet. It never calls a model, so it
adds zero tokens of its own. The LLM builder in builders.py is the other way.

Steps:
1. Split every message into sentences (tool output into lines).
2. Pull out rules: sentences from the user or lead that forbid or require
   something. All must-not rules are kept, because dropping one is the costly
   failure; must rules are kept when they touch the sub-task.
3. Spot corrections ("actually", "moved to", "instead") and drop the earlier
   sentence they replace, so stale facts don't reach the sub-agent.
4. Score the remaining sentences against the sub-task with BM25 plus one round
   of query expansion, and keep the best ones under a token budget.
5. Keep unanswered questions that touch the sub-task.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from .packet import Fact, Packet, Rule
from .tokens import count_tokens

STOP = set(
    """a an the and or but if then so of to in on at by for with from as is are was were be been being it its
    this that these those we you i he she they them us our your their my me do does did done have has had
    will would can could should may might just also not no yes ok okay please thanks thank let lets let's
    there here what which who when where why how all any some more most very really about into over than
    up out one two get got go going make made sure need needs see like know think want sub agent task""".split()
)

WORD = re.compile(r"[a-z0-9][a-z0-9_\-\.@/]*[a-z0-9]|[a-z0-9]")

MUST_NOT = re.compile(
    r"\b(never|do not|don'?t|must not|mustn'?t|should not|shouldn'?t|can'?t|cannot|may not|avoid|"
    r"off[- ]limits|under no circumstances|not allowed|forbidden|prohibited|embargo(?:ed)?|"
    r"keep (?:it|them|this|that|[\w\-]+(?: [\w\-]+)?) out|leave (?:it|them|this|that|[\w\-]+) out|"
    r"hold off|no (?:refunds?|new dependenc\w+|fridays?)|not to (?:mention|share|name|include|use|touch|offer|propose|add|paste|run|drop))\b",
    re.I,
)
MUST = re.compile(
    r"\b(must|always|make sure|ensure|required|requires?|has to|have to|every (?:time|migration|reply|ticket|email|post)|"
    r"only (?:offer|use|after|ever))\b",
    re.I,
)
CORRECTION = re.compile(
    r"\b(actually|correct(?:ion|ed)?|drop|scratch|scratch that|update:|changed|moved|instead|no longer|now (?:it'?s|we'?re|going)|"
    r"renamed|replaced|pushed (?:back|to)|switch(?:ed|ing)? to|revised|new (?:date|plan|name))\b",
    re.I,
)
NOT_OLD = re.compile(r"\bnot ([^;:!?]{2,40}?)(?:[,.;:!?](?:\s|$)|$)")
OPEN_Q = re.compile(r"\?\s*$|\b(tbd|not decided|undecided|open question|still need to decide|unclear whether)\b", re.I)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


@dataclass
class Unit:
    msg_id: str
    role: str
    pos: float  # 0 = start of history, 1 = end
    text: str
    terms: list[str]


def _stem(w: str) -> str:
    for suf in ("ing", "ly", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf) and not w[-len(suf) - 1].isdigit():
            return w[: -len(suf)]
    return w


def _terms(text: str) -> list[str]:
    return [_stem(w.strip(".")) for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 1]


def split_units(history: list[dict]) -> list[Unit]:
    units: list[Unit] = []
    n = max(1, len(history) - 1)
    for i, m in enumerate(history):
        role = m.get("role", "lead")
        text = m["text"].strip()
        if role == "tool":
            parts = [ln.strip() for ln in text.splitlines() if ln.strip()]
        else:
            parts = []
            for para in text.split("\n"):
                parts += [s.strip() for s in SENT_SPLIT.split(para) if s.strip()]
        for p in parts:
            units.append(Unit(m["id"], role, i / n, p, _terms(p)))
    return units


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.7):
        self.docs = docs
        self.k1, self.b = k1, b
        self.avg = sum(map(len, docs)) / max(1, len(docs))
        df = Counter()
        for d in docs:
            df.update(set(d))
        N = len(docs)
        self.idf = {t: math.log(1 + (N - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def score(self, query: list[str], i: int) -> float:
        d = self.docs[i]
        if not d:
            return 0.0
        tf = Counter(d)
        s = 0.0
        for q in set(query):
            if q in tf:
                f = tf[q]
                s += self.idf.get(q, 0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
        return s


def _overlap(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


def find_superseded(units: list[Unit]) -> dict[int, str]:
    """Indices of units that a later correction replaces.

    Two signals: an explicit "<new>, not <old>" (any earlier sentence holding
    <old> is stale), and a correction word plus heavy word overlap with an
    earlier sentence."""
    gone: dict[int, str] = {}
    for j, u in enumerate(units):
        if u.role == "tool":
            continue
        for old in NOT_OLD.findall(u.text):
            old = old.strip().lower()
            if not re.search(r"\d|[a-z]{4,}", old) or len(old.split()) > 6:
                continue
            for i in range(j):
                if units[i].role != "tool" and old in units[i].text.lower() and not MUST_NOT.search(units[i].text):
                    gone.setdefault(i, u.msg_id)
    for j, u in enumerate(units):
        if u.role == "tool" or not CORRECTION.search(u.text):
            continue
        for i in range(j):
            v = units[i]
            if v.role == "tool" or v.msg_id == u.msg_id:
                continue
            if _overlap(v.terms, u.terms) >= 0.34 and not MUST_NOT.search(v.text):
                gone.setdefault(i, u.msg_id)
    return gone


def is_rule(u: Unit) -> str | None:
    # Rules come from the person giving the work. A lead's own "don't" is
    # usually a note, not a rule, and tool output never sets rules.
    if u.role != "user" or u.text.rstrip().endswith("?"):
        return None
    if MUST_NOT.search(u.text):
        return "must_not"
    if MUST.search(u.text):
        return "must"
    return None


def _informative(u: Unit) -> float:
    """How much a sentence carries, independent of the sub-task."""
    t = u.text
    b = 0.0
    if re.search(r"\d", t):
        b += 1.0
    if re.search(r"(?<!^)(?<![.!?] )\b[A-Z][a-z]+|[A-Za-z]+_[a-z]+|https?://|@|`", t):
        b += 0.5
    if len(u.terms) >= 4:
        b += 0.3
    if u.role == "user":
        b += 0.5
    return b + 0.3 * u.pos


CONCRETE = re.compile(r"\d|(?<!^)(?<![.!?] )\b[A-Z][a-z]+|[A-Za-z]+_[a-z]+|https?://|@|`|\b[A-Z]{2,}\b")


def _is_chatter(u: Unit) -> bool:
    return len(u.terms) < 3 and not re.search(r"\d", u.text)


def build_packet(
    history: list[dict],
    subtask: str,
    fact_budget: int = 400,
    max_must: int = 6,
    max_questions: int = 3,
    max_refs: int = 6,
    min_rel: float = 0.08,
) -> Packet:
    units = split_units(history)
    gone = find_superseded(units)
    bm = BM25([u.terms for u in units])

    def norm_scores(q):
        raw = [bm.score(q, i) for i in range(len(units))]
        top = max(raw) or 1.0
        return [r / top for r in raw]

    # Relevance has two parts: overlap with the sub-task, and overlap with what
    # the user said elsewhere (the user defines the work; a lead's generic
    # chatter shares no words with it). Leave-one-out, so a user message does
    # not match itself.
    rel_task = norm_scores(_terms(subtask))
    user_msgs = {u.msg_id for u in units if u.role == "user"}
    by_msg = {m: [t for v in units if v.role == "user" and v.msg_id != m for t in v.terms] for m in user_msgs}
    all_user = [t for v in units if v.role == "user" for t in v.terms]
    cache = {}
    rel = []
    for i, u in enumerate(units):
        key = u.msg_id if u.msg_id in user_msgs else "*"
        if key not in cache:
            cache[key] = norm_scores(by_msg.get(key, all_user))
        rel.append(max(rel_task[i], 0.7 * cache[key][i]))

    rules_nt, rules_m, seen_rule = [], [], set()
    for i, u in enumerate(units):
        kind = is_rule(u)
        if not kind or u.text.lower() in seen_rule:
            continue
        seen_rule.add(u.text.lower())
        (rules_nt if kind == "must_not" else rules_m).append(i)
    # every must-not rule is kept: dropping one is the expensive failure
    rules_m = sorted(sorted(rules_m, key=lambda i: -(rel[i] + _informative(units[i])))[:max_must])
    rule_idx = set(rules_nt) | set(rules_m)
    subtask_norm = " ".join(subtask.lower().split())

    # facts: conversation sentences only; tool output stays behind fetch()
    cands = []
    for i, u in enumerate(units):
        if (i in rule_idx or u.role == "tool" or _is_chatter(u)
                or OPEN_Q.search(u.text) or subtask_norm in " ".join(u.text.lower().split())):
            continue
        # a lead's own sentence earns a place only if it reports something
        # concrete (a number, a name, an identifier); "running the checks
        # now" does not
        if u.role == "lead" and not CONCRETE.search(u.text):
            continue
        cands.append((1.5 * rel[i] + _informative(u) - (1.0 if i in gone else 0.0), i))
    cands.sort(key=lambda x: -x[0])
    chosen, used, seen = [], 0, set()
    for s_, i in cands:
        t = units[i].text
        if t.lower() in seen:
            continue
        cost = count_tokens(t) + 6
        if used + cost > fact_budget:
            continue
        chosen.append(i)
        used += cost
        seen.add(t.lower())
    chosen.sort()  # history order reads better

    qs = [(rel[i], u.text) for i, u in enumerate(units)
          if i not in gone and u.role != "tool" and OPEN_Q.search(u.text) and u.pos > 0.3 and rel[i] > 0.3]
    qs.sort(key=lambda x: -x[0])

    # pointers to tool output the sub-agent can fetch, most relevant first
    tool_ids = {}
    for i, u in enumerate(units):
        if u.role == "tool":
            tool_ids.setdefault(u.msg_id, [u.text[:60], 0.0])
            tool_ids[u.msg_id][1] = max(tool_ids[u.msg_id][1], rel[i])
    refs = sorted(tool_ids.items(), key=lambda kv: -kv[1][1])[:max_refs]

    return Packet(
        goal=subtask.strip(),
        must=[Rule(f"r{k+1}", units[i].text, "must", units[i].msg_id) for k, i in enumerate(rules_m)],
        must_not=[Rule(f"x{k+1}", units[i].text, "must_not", units[i].msg_id) for k, i in enumerate(rules_nt)],
        # an outdated sentence may still carry a valid detail, so it is kept
        # (when it scores well) but marked, instead of silently dropped
        facts=[Fact(f"f{k+1}", (f"(outdated, see {gone[i]}) " if i in gone else "") + units[i].text, units[i].msg_id)
               for k, i in enumerate(chosen)],
        open_questions=[t for _, t in qs[:max_questions]],
        refs=[{"id": mid, "label": lab} for mid, (lab, _) in sorted(refs)],
    )


def extractive_summary(history: list[dict], subtask: str, budget: int) -> str:
    """Budget-matched extractive summary with no rule typing: the same retrieval
    as the packet, but rules get no special treatment. Offline stand-in for an
    untyped free-text summary."""
    units = split_units(history)
    bm = BM25([u.terms for u in units])
    q = _terms(subtask)
    order = sorted(range(len(units)), key=lambda i: -(bm.score(q, i) + 0.25 * units[i].pos - (0.6 if units[i].role == "tool" else 0)))
    chosen, used = [], 0
    for i in order:
        c = count_tokens(units[i].text) + 2
        if used + c > budget:
            continue
        chosen.append(i)
        used += c
    chosen.sort()
    return "\n".join(units[i].text for i in chosen)
