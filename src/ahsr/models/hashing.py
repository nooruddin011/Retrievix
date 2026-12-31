"""Offline stand-in encoders (no downloads, no GPU).

For CI, tests and quick demos only. They exercise the full pipeline (Qdrant named vectors,
RRF, router, agent) but are NOT a substitute for the trained PyTorch models.
  - HashDenseEncoder : hashed character n-grams -> fuzzy lexical similarity
  - HashSparseEncoder: exact tokens (identifiers kept whole) + a small hand-written synonym
                       table that mimics SPLADE-style term expansion
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

import numpy as np

from ahsr.types import SparseVec

_GROUPS = [
    {"billing", "billed", "invoice", "invoices", "charge", "charges", "payment", "receipt", "receipts"},
    {"stop", "cancel", "terminate", "end", "unsubscribe", "discontinue"},
    {"subscription", "plan", "billing", "renewal"},
    {"unauthorized", "401", "token", "authentication", "credential", "credentials"},
    {"preview", "dry-run", "dry_run", "plan", "simulate"},
    {"datacenter", "location", "region", "regions"},
    {"throttled", "throttle", "rate", "limit", "requests", "backoff", "slow"},
    {"signature", "hmac", "verify", "verification", "webhook"},
    {"card", "payment", "credit"},
    {"retry", "retries", "backoff"},
]
EXPANSIONS: dict[str, set[str]] = {}
for _g in _GROUPS:
    for _w in _g:
        EXPANSIONS.setdefault(_w, set()).update(_g - {_w})

_TOKEN = re.compile(r"[a-z0-9_]+(?:[-.:][a-z0-9_]+)*", re.I)
_SPLIT = re.compile(r"[-_.:]")


def tokenize(text: str) -> list[str]:
    """Lowercased tokens; compound identifiers are kept whole AND split into parts."""
    out: list[str] = []
    for tok in _TOKEN.findall(text.lower()):
        out.append(tok)
        parts = [p for p in _SPLIT.split(tok) if p]
        if len(parts) > 1:
            out.extend(parts)
    return out


def _h(s: str, mod: int) -> int:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) % mod


class HashDenseEncoder:
    dim = 256

    def encode(self, texts: list[str], is_query: bool = False, **_) -> np.ndarray:
        vecs = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, t in enumerate(texts):
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                padded = f"^{w}$"
                for i in range(len(padded) - 2):
                    vecs[r, _h(padded[i:i + 3], self.dim)] += 1.0
            n = np.linalg.norm(vecs[r])
            if n:
                vecs[r] /= n
        return vecs


class HashSparseEncoder:
    SPACE = 2 ** 20

    def encode(self, texts: list[str], is_query: bool = False, **_) -> list[SparseVec]:
        out = []
        for t in texts:
            weights: dict[int, float] = {}
            for tok, tf in Counter(tokenize(t)).items():
                w = 1.0 + math.log(tf)
                i = _h(tok, self.SPACE)
                weights[i] = max(weights.get(i, 0.0), w)
                for exp in EXPANSIONS.get(tok, ()):          # learned-expansion stand-in
                    j = _h(exp, self.SPACE)
                    weights[j] = max(weights.get(j, 0.0), 0.4 * w)
            idx = sorted(weights)
            out.append(SparseVec(idx, [weights[i] for i in idx]))
        return out
