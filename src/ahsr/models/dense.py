"""Dense bi-encoder (PyTorch + Hugging Face Transformers)."""
from __future__ import annotations

import numpy as np

from ahsr.models.runtime import LazyModel, from_disk_first


def pool(hidden, attention_mask, mode: str = "cls"):
    """Pool token embeddings [B,L,H] into sentence embeddings [B,H]. Shared with the trainer."""
    if mode == "cls":
        return hidden[:, 0]
    mask = attention_mask.unsqueeze(-1).type_as(hidden)
    return (hidden * mask).sum(1) / mask.sum(1).clamp(min=1e-9)


class HFDenseEncoder(LazyModel):
    def __init__(self, model_name: str, pooling: str = "cls", query_prefix: str = "",
                 device: str | None = None, max_length: int = 512, batch_size: int = 8,
                 threads: int = 0, cache_dir: str = ""):
        super().__init__(model_name, device=device, threads=threads, cache_dir=cache_dir)
        self.pooling, self.query_prefix, self.max_length = pooling, query_prefix, max_length
        self.batch_size, self._dim = batch_size, 0

    @property
    def dim(self) -> int:
        """Vector size, read from the model's small config file so that asking doesn't load the weights."""
        if not self._dim:
            from transformers import AutoConfig
            self._dim = int(from_disk_first(AutoConfig, self.model_name, self.cache_dir).hidden_size)
        return self._dim

    def encode(self, texts: list[str], is_query: bool = False, batch_size: int | None = None) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        self.load()
        torch, batch_size = self.torch, batch_size or self.batch_size
        if is_query and self.query_prefix:
            texts = [self.query_prefix + t for t in texts]
        out = []
        with self._run_lock, torch.inference_mode():
            for i in range(0, len(texts), batch_size):
                b = self.tok(texts[i:i + batch_size], padding=True, truncation=True,
                             max_length=self.max_length, return_tensors="pt").to(self.device)
                emb = pool(self.model(**b).last_hidden_state, b["attention_mask"], self.pooling)
                out.append(torch.nn.functional.normalize(emb, dim=-1).cpu().numpy())
        return np.concatenate(out)
