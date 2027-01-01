"""A small in-process metrics registry, rendered in the Prometheus text format at ``GET /metrics``.

Labels must come from a fixed set (route templates, provider names), never from user input.
"""
from __future__ import annotations

import threading
from bisect import bisect_left

BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)


def _labels(labels: tuple, extra: str = "") -> str:
    parts = [f'{k}="{v}"' for k, v in labels] + ([extra] if extra else [])
    return "{" + ",".join(parts) + "}" if parts else ""


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self._help: dict[str, str] = {}
        self._counters: dict[str, dict[tuple, float]] = {}
        self._histograms: dict[str, dict[tuple, list]] = {}         # [bucket counts..., +Inf], sum

    def count(self, name: str, help_: str, **labels: str) -> None:
        key = tuple(sorted(labels.items()))
        with self._lock:
            self._help[name] = help_
            series = self._counters.setdefault(name, {})
            series[key] = series.get(key, 0) + 1

    def observe(self, name: str, help_: str, seconds: float, **labels: str) -> None:
        key = tuple(sorted(labels.items()))
        with self._lock:
            self._help[name] = help_
            counts, total = self._histograms.setdefault(name, {}).get(key, ([0] * (len(BUCKETS) + 1), 0.0))
            counts[bisect_left(BUCKETS, seconds)] += 1
            self._histograms[name][key] = [counts, total + seconds]

    def render(self, gauges: dict[str, tuple[str, float]] | None = None) -> str:
        out: list[str] = []
        with self._lock:
            for name, series in sorted(self._counters.items()):
                out += [f"# HELP {name} {self._help[name]}", f"# TYPE {name} counter"]
                out += [f"{name}{_labels(k)} {v:g}" for k, v in sorted(series.items())]
            for name, hist in sorted(self._histograms.items()):
                out += [f"# HELP {name} {self._help[name]}", f"# TYPE {name} histogram"]
                for key, (counts, total) in sorted(hist.items()):
                    running = 0
                    for edge, n in zip((*map(str, BUCKETS), "+Inf"), counts):
                        running += n
                        le = f'le="{edge}"'
                        out.append(f"{name}_bucket{_labels(key, le)} {running}")
                    out += [f"{name}_sum{_labels(key)} {total:.6f}", f"{name}_count{_labels(key)} {running}"]
        for name, (help_, value) in (gauges or {}).items():
            out += [f"# HELP {name} {help_}", f"# TYPE {name} gauge", f"{name} {value:g}"]
        return "\n".join(out) + "\n"


METRICS = Metrics()
