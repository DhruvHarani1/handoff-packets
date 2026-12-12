"""Token counting.

Uses tiktoken's o200k_base encoding when it is installed and its encoding file
is available. Otherwise falls back to a deterministic estimator, so offline
numbers are always reproducible. Live runs record the provider's own counts.
"""
from __future__ import annotations

import math
import re

_ENC = None
_NAME = "estimate-v1"

try:  # pragma: no cover - depends on the machine
    import tiktoken

    _ENC = tiktoken.get_encoding("o200k_base")
    _NAME = "tiktoken/o200k_base"
except Exception:  # missing package or encoding file could not be downloaded
    _ENC = None

_PIECE = re.compile(r"[A-Za-z]+|\d+|\s+|[^\sA-Za-z\d]")


def _estimate(text: str) -> int:
    """Roughly BPE-like: words cost ~1 token per 5 letters, digits 1 per 3,
    punctuation 1 each, runs of whitespace are mostly free."""
    n = 0
    for piece in _PIECE.findall(text):
        if piece.isspace():
            n += piece.count("\n") // 2  # blank lines cost a little
        elif piece[0].isalpha():
            n += max(1, math.ceil(len(piece) / 5))
        elif piece[0].isdigit():
            n += max(1, math.ceil(len(piece) / 3))
        else:
            n += 1
    return n


def count_tokens(text: str) -> int:
    if not text:
        return 0
    if _ENC is not None:
        return len(_ENC.encode(text))
    return _estimate(text)


def tokenizer_name() -> str:
    return _NAME
