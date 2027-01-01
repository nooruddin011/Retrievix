"""Shared CPU-friendly loading for Hugging Face models: on first use, one at a time, few threads."""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger(__name__)
_LOAD_LOCK = threading.Lock()               # loading peaks above the resting size, so never load two at once


def cpu_threads(requested: int = 0) -> int:
    """0 = automatic: half the logical CPUs, at most 4, so the rest of the machine stays usable."""
    return requested if requested > 0 else max(1, min(4, (os.cpu_count() or 2) // 2))


def from_disk_first(auto_class, name: str, cache_dir: str | None = None):
    """Use the copy on disk without asking Hugging Face about it: quicker, and it works with no internet connection.
    Only a model that isn't there (or isn't complete) is downloaded."""
    try:
        return auto_class.from_pretrained(name, cache_dir=cache_dir, local_files_only=True)
    except (OSError, ValueError):
        log.info("downloading %s", name)
        return auto_class.from_pretrained(name, cache_dir=cache_dir)


class LazyModel:
    """Holds a tokenizer and a model that are loaded by the first call that needs them."""
    auto_class = "AutoModel"

    def __init__(self, model_name: str, *, device: str | None = None, threads: int = 0, cache_dir: str = ""):
        self.model_name, self._device, self._threads = model_name, device, threads
        self.cache_dir = cache_dir or None
        self.tok = self.model = self.torch = None
        self.device = device or "cpu"
        self._run_lock = threading.Lock()   # parallel sub-questions take turns: same speed, a fraction of the memory

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if self.loaded:
            return
        with _LOAD_LOCK:
            if self.loaded:
                return
            t0 = time.perf_counter()
            import torch
            import transformers
            self.torch = torch
            self.device = self._device or ("cuda" if torch.cuda.is_available() else "cpu")
            if self.device == "cpu":
                torch.set_num_threads(cpu_threads(self._threads))
            self.tok = from_disk_first(transformers.AutoTokenizer, self.model_name, self.cache_dir)
            model = from_disk_first(getattr(transformers, self.auto_class), self.model_name, self.cache_dir)
            self.model = model.to(self.device).eval()       # assigned last: `loaded` implies ready
            log.info("loaded %s on %s in %.1fs", self.model_name, self.device, time.perf_counter() - t0)
