"""Build a handoff packet from a history file.

  python -m handoff history.json "Write the migration that adds the column"
  python -m handoff history.json "..." --json
  python -m handoff history.json "..." --llm gemini   # model-built packet

history.json is a list of {"id", "role" ("user"|"lead"|"tool"), "text"}.
"""
import argparse
import json
import sys

from . import builders
from .tokens import count_tokens, tokenizer_name


def main():
    ap = argparse.ArgumentParser(prog="python -m handoff")
    ap.add_argument("history")
    ap.add_argument("subtask")
    ap.add_argument("--budget", type=int, default=400, help="token budget for facts (no-model builder)")
    ap.add_argument("--llm", help="provider for a model-built packet: gemini, anthropic or openai")
    ap.add_argument("--model")
    ap.add_argument("--json", action="store_true", help="print the packet as JSON")
    a = ap.parse_args()
    data = json.load(open(a.history))
    history = data["history"] if isinstance(data, dict) else data
    if a.llm:
        from .llm import make
        h = builders.packet_llm(history, a.subtask, llm=make(a.llm, a.model))
    else:
        h = builders.packet(history, a.subtask, fact_budget=a.budget)
    print(h.packet.to_json() if a.json and h.packet else h.text)
    full = builders.full(history, a.subtask).tokens
    print(f"\n[{h.tokens} tokens vs {full} for the full history, {tokenizer_name()}]", file=sys.stderr)


if __name__ == "__main__":
    main()
