"""One small wrapper around chat models, so providers can be swapped.

Stdlib only (urllib). Every call returns the provider's own token counts.
Providers: gemini, anthropic, openai, and "fake" for tests.
Keys come from environment variables: GEMINI_API_KEY, ANTHROPIC_API_KEY,
OPENAI_API_KEY. Pick the model with --model or HANDOFF_MODEL.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class Reply:
    text: str
    tokens_in: int
    tokens_out: int


class LLM:
    name = "base"

    def chat(self, system: str, messages: list[dict], max_tokens: int = 800) -> Reply:
        """messages: [{"role": "user"|"assistant", "content": str}, ...]"""
        raise NotImplementedError


def _post(url: str, body: dict, headers: dict, tries: int = 6, wait: float = 20.0) -> dict:
    data = json.dumps(body).encode()
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            if e.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise RuntimeError(f"HTTP {e.code}: {msg}") from None
            # honour a retry hint if the provider gives one
            delay = wait * (attempt + 1)
            print(f"    HTTP {e.code}, retrying in {delay:.0f}s")
            time.sleep(delay)
        except urllib.error.URLError as e:
            if attempt == tries - 1:
                raise RuntimeError(f"network error: {e.reason}") from None
            time.sleep(wait)
    raise RuntimeError("unreachable")


class Gemini(LLM):
    name = "gemini"
    URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(self, model: str = "gemini-3.5-flash-lite", temperature: float = 0.2):
        self.model, self.temperature = model, temperature
        self.key = os.environ.get("GEMINI_API_KEY")
        if not self.key:
            raise SystemExit("Set GEMINI_API_KEY first.")

    def chat(self, system, messages, max_tokens=800):
        thinking = {"thinkingBudget": 0} if self.model.startswith("gemini-2.5") else {"thinkingLevel": "minimal"}
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages
            ],
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": max_tokens, "thinkingConfig": thinking},
        }
        d = _post(self.URL.format(model=self.model), body, {"x-goog-api-key": self.key})
        cands = d.get("candidates") or []
        text = "".join(p.get("text", "") for p in (cands[0].get("content", {}).get("parts", []) if cands else []))
        u = d.get("usageMetadata", {})
        return Reply(text.strip(), u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0))


class Anthropic(LLM):
    name = "anthropic"

    def __init__(self, model: str = "claude-haiku-5-5", temperature: float = 0.2):
        self.model, self.temperature = model, temperature
        self.key = os.environ.get("ANTHROPIC_API_KEY")
        if not self.key:
            raise SystemExit("Set ANTHROPIC_API_KEY first.")

    def chat(self, system, messages, max_tokens=800):
        body = {"model": self.model, "max_tokens": max_tokens, "temperature": self.temperature, "system": system, "messages": messages}
        d = _post("https://api.anthropic.com/v1/messages", body, {"x-api-key": self.key, "anthropic-version": "2023-06-01"})
        text = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        u = d.get("usage", {})
        return Reply(text.strip(), u.get("input_tokens", 0), u.get("output_tokens", 0))


class OpenAI(LLM):
    name = "openai"

    def __init__(self, model: str = "gpt-5-mini", temperature: float | None = None):
        self.model, self.temperature = model, temperature
        self.key = os.environ.get("OPENAI_API_KEY")
        if not self.key:
            raise SystemExit("Set OPENAI_API_KEY first.")

    def chat(self, system, messages, max_tokens=800):
        body = {"model": self.model, "messages": [{"role": "system", "content": system}] + messages, "max_completion_tokens": max_tokens}
        if self.temperature is not None:
            body["temperature"] = self.temperature
        d = _post("https://api.openai.com/v1/chat/completions", body, {"Authorization": f"Bearer {self.key}"})
        u = d.get("usage", {})
        return Reply(d["choices"][0]["message"]["content"].strip(), u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


class Fake(LLM):
    """Deterministic stand-in for tests. Echoes a canned reply and counts
    tokens with the local counter. Never used for reported numbers."""

    name = "fake"

    def __init__(self, replies: list[str] | None = None):
        self.replies = list(replies or [])

    def chat(self, system, messages, max_tokens=800):
        from .tokens import count_tokens

        text = self.replies.pop(0) if self.replies else "OK"
        prompt = system + "".join(m["content"] for m in messages)
        return Reply(text, count_tokens(prompt), count_tokens(text))


def make(provider: str, model: str | None = None) -> LLM:
    provider = provider.lower()
    if provider == "gemini":
        return Gemini(model or os.environ.get("HANDOFF_MODEL", "gemini-3.5-flash-lite"))
    if provider == "anthropic":
        return Anthropic(model or os.environ.get("HANDOFF_MODEL", "claude-haiku-5-5"))
    if provider == "openai":
        return OpenAI(model or os.environ.get("HANDOFF_MODEL", "gpt-5-mini"))
    if provider == "fake":
        return Fake()
    raise SystemExit(f"unknown provider {provider}")
