"""The handoff packet: five typed fields instead of a whole history."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field


@dataclass
class Rule:
    id: str
    text: str
    kind: str  # "must" or "must_not"
    source: str = ""  # id of the history message it came from


@dataclass
class Fact:
    id: str
    text: str
    source: str = ""  # message id; fetch(source) returns the full message


@dataclass
class Packet:
    goal: str
    must: list[Rule] = field(default_factory=list)
    must_not: list[Rule] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    # optional: raw material (tool output, files) left out but fetchable by id
    refs: list[dict] = field(default_factory=list)

    # ---- serialisation -------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, d: dict) -> "Packet":
        return cls(
            goal=d.get("goal", ""),
            must=[Rule(**{**r, "kind": "must"}) for r in d.get("must", [])],
            must_not=[Rule(**{**r, "kind": "must_not"}) for r in d.get("must_not", [])],
            facts=[Fact(**f) for f in d.get("facts", [])],
            open_questions=list(d.get("open_questions", [])),
            refs=list(d.get("refs", [])),
        )

    # ---- what the sub-agent actually reads -----------------------------
    def render(self, with_fetch_hint: bool = True) -> str:
        """Compact plain-text rendering. Plain lines cost fewer tokens than
        JSON and models read them well."""
        out = [f"GOAL: {self.goal}"]
        if self.must_not:
            out.append("MUST NOT (hard rules, never break these):")
            out += [f"- [{r.id}] {r.text}" for r in self.must_not]
        if self.must:
            out.append("MUST:")
            out += [f"- [{r.id}] {r.text}" for r in self.must]
        if self.facts:
            out.append("FACTS:")
            out += [f"- [{f.id}] {f.text}" + (f" (src {f.source})" if f.source else "") for f in self.facts]
        if self.open_questions:
            out.append("OPEN QUESTIONS:")
            out += [f"- {q}" for q in self.open_questions]
        if self.refs:
            out.append("LEFT OUT (fetch by id): " + "; ".join(f"{r['id']} {r['label']}" for r in self.refs))
        if with_fetch_hint:
            out.append("If you need the full text behind a fact, reply with only a line FETCH: <id>.")
        return "\n".join(out)

    def validate(self) -> list[str]:
        """Return a list of problems; empty means the packet is well formed."""
        problems = []
        if not self.goal.strip():
            problems.append("goal is empty")
        ids = [r.id for r in self.must + self.must_not] + [f.id for f in self.facts]
        if len(ids) != len(set(ids)):
            problems.append("duplicate ids")
        for r in self.must + self.must_not:
            if not r.text.strip():
                problems.append(f"rule {r.id} is empty")
        return problems
