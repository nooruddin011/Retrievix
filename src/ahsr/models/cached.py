"""LRU cache for query embeddings. The agent re-issues the same query across grade/retry steps."""
from __future__ import annotations

from ahsr.util import LRUCache


class CachedEncoder:
    def __init__(self, inner, size: int = 512):
        self.inner = inner
        self._cache = LRUCache(size)

    def encode(self, texts: list[str], is_query: bool = False, **kw):
        if not is_query or len(texts) != 1 or self._cache.maxsize <= 0:
            return self.inner.encode(texts, is_query=is_query, **kw)
        hit = self._cache.get(texts[0])
        if hit is not None:
            return hit
        out = self.inner.encode(texts, is_query=True, **kw)
        self._cache.set(texts[0], out)
        return out

    def __getattr__(self, name):                    # dim, explain(), ... pass through to the real encoder
        return getattr(self.inner, name)
