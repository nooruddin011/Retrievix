"""A 2-D picture of the index: every passage placed by meaning, with links between close neighbours.

Positions are the first two principal components of the dense vectors. Squeezing hundreds of dimensions into
two loses detail, so links use the original vectors: two dots can look close without being related.
"""
from __future__ import annotations

import numpy as np

MAX_POINTS = 1500


class KnowledgeMap:
    def __init__(self, points: list[dict], vectors: np.ndarray, total: int):
        self.total, self.points, self.links = total, points, []
        if not points:
            return
        v = np.asarray(vectors, dtype=np.float32)
        self._mean = v.mean(axis=0)
        centred = v - self._mean
        k = min(2, *v.shape) if len(points) > 1 else 0
        if k:
            _, _, axes = np.linalg.svd(centred, full_matrices=False)
            axes = axes[:k]
            # a component's sign is arbitrary: fix it, so the map doesn't flip between restarts
            self._axes = axes * np.where(axes[np.arange(k), np.abs(axes).argmax(1)] < 0, -1, 1)[:, None]
        else:
            self._axes = np.zeros((0, v.shape[1]), np.float32)
        xy = self._project(centred)
        self._scale = np.maximum(np.abs(xy).max(axis=0), 1e-6)
        for p, (x, y) in zip(points, xy / self._scale):
            p["x"], p["y"] = round(float(x), 4), round(float(y), 4)
        self.links = self._links(v)

    def _project(self, centred: np.ndarray) -> np.ndarray:
        xy = centred @ self._axes.T
        return np.pad(xy, ((0, 0), (0, 2 - xy.shape[1])))

    @staticmethod
    def _links(v: np.ndarray, per_point: int = 2) -> list[list]:
        n = len(v)
        if n < 2:
            return []
        unit = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        sim = unit @ unit.T
        np.fill_diagonal(sim, -1)
        pairs = {}
        for i in range(n):
            for j in np.argsort(sim[i])[::-1][:per_point]:
                pairs[tuple(sorted((i, int(j))))] = round(float(sim[i, j]), 3)
        return [[a, b, s] for (a, b), s in sorted(pairs.items())]

    def locate(self, vector: np.ndarray) -> tuple[float, float]:
        """Where a question falls, kept inside the picture."""
        if not self.points:
            return 0.0, 0.0
        xy = self._project(np.asarray(vector, np.float32)[None, :] - self._mean)[0] / self._scale
        return tuple(round(float(c), 4) for c in np.clip(xy, -1.1, 1.1))

    def as_dict(self) -> dict:
        return {"points": self.points, "links": self.links, "total": self.total, "shown": len(self.points)}
