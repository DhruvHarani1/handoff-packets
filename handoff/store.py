"""fetch(id): lets the sub-agent pull the full message behind a fact."""
from __future__ import annotations

import re

FETCH_LINE = re.compile(r"^\s*FETCH:\s*([A-Za-z0-9_\-]+)\s*$", re.MULTILINE)


class FactStore:
    def __init__(self, history: list[dict]):
        self._by_id = {m["id"]: m for m in history}
        self.calls: list[str] = []

    def fetch(self, msg_id: str) -> str:
        self.calls.append(msg_id)
        m = self._by_id.get(msg_id)
        if m is None:
            return f"[{msg_id}] not found"
        return f"[{m['id']} {m['role']}] {m['text']}"

    @staticmethod
    def requested_ids(model_output: str) -> list[str]:
        return FETCH_LINE.findall(model_output)
