"""Learned sparse encoder (SPLADE-style).

Each text becomes a vector over the model's vocabulary:
    w_j = max_i log(1 + ReLU(logit_ij))
Terms that never appear in the text can still receive weight (learned expansion),
e.g. "billing" -> "subscription", "invoice".
"""
from __future__ import annotations

from ahsr.models.runtime import LazyModel
from ahsr.types import SparseVec


def splade_activations(logits, attention_mask):
    """logits [B,L,V], mask [B,L] -> sparse-ish activations [B,V]. Differentiable (used in training)."""
    import torch

    x = torch.log1p(torch.relu(logits)) * attention_mask.unsqueeze(-1)
    return x.max(dim=1).values


class HFSparseEncoder(LazyModel):
    auto_class = "AutoModelForMaskedLM"

    def __init__(self, model_name: str, max_terms: int = 256, device: str | None = None,
                 max_length: int = 384, batch_size: int = 8, threads: int = 0, cache_dir: str = ""):
        super().__init__(model_name, device=device, threads=threads, cache_dir=cache_dir)
        self.max_terms, self.max_length, self.batch_size = max_terms, max_length, batch_size

    def encode(self, texts: list[str], is_query: bool = False, batch_size: int | None = None) -> list[SparseVec]:
        if not texts:
            return []
        self.load()
        torch, out, batch_size = self.torch, [], batch_size or self.batch_size
        special = set(self.tok.all_special_ids)
        with self._run_lock, torch.inference_mode():
            for i in range(0, len(texts), batch_size):
                b = self.tok(texts[i:i + batch_size], padding=True, truncation=True,
                             max_length=self.max_length, return_tensors="pt").to(self.device)
                acts = splade_activations(self.model(**b).logits, b["attention_mask"])
                for row in acts:
                    vals, idx = torch.topk(row, k=min(self.max_terms, row.numel()))
                    pairs = [(int(j), float(v)) for j, v in zip(idx.tolist(), vals.tolist())
                             if v > 0 and j not in special]
                    pairs.sort()
                    out.append(SparseVec([p[0] for p in pairs], [p[1] for p in pairs]))
        return out

    def explain(self, text: str, top: int = 15) -> list[tuple[str, float]]:
        """Top weighted vocabulary terms, including expansions. Handy for demos/debugging."""
        sv = self.encode([text])[0]
        pairs = sorted(zip(sv.indices, sv.values), key=lambda p: -p[1])[:top]
        return [(self.tok.convert_ids_to_tokens(i), round(v, 3)) for i, v in pairs]
