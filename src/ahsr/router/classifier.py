"""Fine-tuned transformer router (see training/train_router.py). Blended with the heuristic."""
from __future__ import annotations

from ahsr.config import Settings
from ahsr.models.runtime import LazyModel
from ahsr.router.heuristic import HeuristicRouter, RouteDecision, identifier_probability, to_decision


class TransformerRouter(LazyModel):
    auto_class = "AutoModelForSequenceClassification"

    def __init__(self, model_path: str, blend: float = 0.7, device: str | None = None, threads: int = 0,
                 cache_dir: str = ""):
        super().__init__(model_path, device=device, threads=threads, cache_dir=cache_dir)
        self.blend = blend

    def route(self, query: str) -> RouteDecision:
        self.load()
        b = self.tok(query, truncation=True, max_length=64, return_tensors="pt").to(self.device)
        with self._run_lock, self.torch.inference_mode():
            p_model = float(self.model(**b).logits.softmax(-1)[0, 1])    # label 1 = identifier
        p_heur, reasons = identifier_probability(query)
        p = self.blend * p_model + (1 - self.blend) * p_heur
        return to_decision(p, [f"model={p_model:.2f}", *reasons])


def build_router(s: Settings):
    return TransformerRouter(s.router_model, threads=s.torch_threads, cache_dir=s.model_cache_dir) if s.router_model else HeuristicRouter()
