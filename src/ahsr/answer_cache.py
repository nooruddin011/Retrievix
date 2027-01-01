"""Keeps recent model-written answers so a repeated question doesn't spend free-tier quota again.

An answer is only as current as the documents behind it, so any change to the library empties the cache.
An answer that was already being written during the change is not stored either (see ``generation``).
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Callable


class AnswerCache:
    def __init__(self, size: int, ttl_s: float, clock: Callable[[], float] = time.monotonic):
        self.size, self.ttl_s, self.clock = size, ttl_s, clock
        self._items: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._lock = threading.Lock()
        self.generation = 0

    @staticmethod
    def _key(question: str) -> str:
        return " ".join(question.split())                # case is kept: it can matter in identifiers

    def get(self, question: str) -> dict | None:
        key = self._key(question)
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if self.clock() - item[0] > self.ttl_s:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return item[1]

    def put(self, question: str, answer: dict, generation: int) -> None:
        """Store an answer that was started at ``generation``; ignored if the documents changed since."""
        with self._lock:
            if self.size <= 0 or generation != self.generation:
                return
            key = self._key(question)
            self._items[key] = (self.clock(), answer)
            self._items.move_to_end(key)
            while len(self._items) > self.size:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self.generation += 1
            self._items.clear()
