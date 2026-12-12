"""The ways a lead agent can hand work to a sub-agent.

Each builder returns a Handoff: the text the sub-agent reads, plus the tokens
the lead spent building it (zero for the ones that need no model call).

No model needed:   full, last_n, extractive, packet
Needs a model:     summary, pact, packet_llm
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .extract import build_packet, extractive_summary
from .llm import LLM
from .packet import Packet
from .tokens import count_tokens


@dataclass
class Handoff:
    method: str
    text: str
    build_in: int = 0
    build_out: int = 0
    fetch_enabled: bool = False
    packet: Packet | None = None
    meta: dict = field(default_factory=dict)

    @property
    def tokens(self) -> int:
        return count_tokens(self.text)


def render_history(history: list[dict]) -> str:
    return "\n\n".join(f"[{m['id']} {m['role']}] {m['text']}" for m in history)


# ---- no model -------------------------------------------------------------

def full(history, subtask, **_):
    return Handoff("full", f"FULL HISTORY:\n{render_history(history)}\n\nYOUR SUB-TASK: {subtask}")


def last_n(history, subtask, n: int = 8, **_):
    return Handoff("last_n", f"RECENT MESSAGES:\n{render_history(history[-n:])}\n\nYOUR SUB-TASK: {subtask}")


def packet(history, subtask, fact_budget: int = 400, **_):
    p = build_packet(history, subtask, fact_budget=fact_budget)
    return Handoff("packet", p.render(), fetch_enabled=True, packet=p)


def extractive(history, subtask, budget: int | None = None, **_):
    """Same token budget as the packet, but no rule typing (offline stand-in
    for an untyped summary)."""
    if budget is None:
        budget = packet(history, subtask).tokens
    body = extractive_summary(history, subtask, budget)
    return Handoff("extractive", f"NOTES:\n{body}\n\nYOUR SUB-TASK: {subtask}")


# ---- needs a model --------------------------------------------------------

SUMMARY_SYS = "You are the lead agent. You are handing one sub-task to a helper agent that has not seen this conversation."
SUMMARY_PROMPT = """Here is the conversation so far:

{history}

Write a concise summary (under 200 words) of what the helper needs to do this sub-task well:
{subtask}

Reply with the summary only."""

PACT_PROMPT = """Here is the conversation so far:

{history}

Compress it for a helper agent who will do this sub-task: {subtask}
Use only short lines of three kinds, nothing else:
ACTION: what was done or decided
STATE: what is true now
RESULT: what came out of it
Reply with the lines only."""

PACKET_PROMPT = """Here is the conversation so far:

{history}

Build a handoff packet for a helper agent who will do this sub-task: {subtask}

Reply with JSON only, in this shape:
{{"goal": "...",
  "must": [{{"id": "r1", "text": "...", "source": "<message id>"}}],
  "must_not": [{{"id": "x1", "text": "...", "source": "<message id>"}}],
  "facts": [{{"id": "f1", "text": "...", "source": "<message id>"}}],
  "open_questions": ["..."]}}

Rules for the packet:
- must_not: every limit, ban or embargo anyone set in the conversation, even ones that seem unrelated. Copy their meaning exactly.
- must: requirements the helper's output has to meet.
- facts: only the facts this sub-task needs, latest values only (if something was changed later, give the new value).
- Keep each item to one short sentence. No commentary."""


def _call(llm: LLM, prompt: str, max_tokens: int = 900):
    r = llm.chat(SUMMARY_SYS, [{"role": "user", "content": prompt}], max_tokens=max_tokens)
    return r


def summary(history, subtask, llm: LLM, **_):
    r = _call(llm, SUMMARY_PROMPT.format(history=render_history(history), subtask=subtask), 500)
    return Handoff("summary", f"SUMMARY FROM THE LEAD:\n{r.text}\n\nYOUR SUB-TASK: {subtask}", r.tokens_in, r.tokens_out)


def pact(history, subtask, llm: LLM, **_):
    r = _call(llm, PACT_PROMPT.format(history=render_history(history), subtask=subtask), 700)
    return Handoff("pact", f"STATE FROM THE LEAD:\n{r.text}\n\nYOUR SUB-TASK: {subtask}", r.tokens_in, r.tokens_out)


def _parse_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in reply")
    return json.loads(m.group(0))


def packet_llm(history, subtask, llm: LLM, **_):
    r = _call(llm, PACKET_PROMPT.format(history=render_history(history), subtask=subtask), 1200)
    try:
        p = Packet.from_dict(_parse_json(r.text))
        if not p.goal:
            p.goal = subtask
        text, ok = p.render(), True
    except Exception as e:  # keep going; count the failure
        p, text, ok = None, f"GOAL: {subtask}\n(packet could not be parsed: {e})", False
    return Handoff("packet_llm", text, r.tokens_in, r.tokens_out, fetch_enabled=True, packet=p, meta={"parsed": ok})


OFFLINE = {"full": full, "last_n": last_n, "extractive": extractive, "packet": packet}
ONLINE = {"summary": summary, "pact": pact, "packet_llm": packet_llm}
ALL = {**OFFLINE, **ONLINE}
