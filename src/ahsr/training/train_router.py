"""Train the query router: a tiny BERT classifier (1 = exact-identifier lookup, 0 = conceptual).

    python -m ahsr.training.train_router --data data/train/router.jsonl --out models/router

The default base (BERT-tiny, 4.4M parameters) trains on a laptop CPU. At the end the result is compared
with the built-in rules on hand-written queries that were not trained on. Use it only if it wins.
"""
from __future__ import annotations

import argparse
import json
import random
import time

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from ahsr.config import get_settings
from ahsr.models.runtime import cpu_threads
from ahsr.router.classifier import TransformerRouter
from ahsr.router.heuristic import identifier_probability


def compare(model_dir: str, rows: list[dict]) -> dict[str, float]:
    """Accuracy of the rules, the model alone and the blend that the app would use."""
    alone, blend = TransformerRouter(model_dir, blend=1.0), TransformerRouter(model_dir)
    scorers = {"rules": lambda q: identifier_probability(q)[0], "model": lambda q: alone.route(q).p_identifier,
               "blend": lambda q: blend.route(q).p_identifier}
    return {name: sum((p(r["query"]) >= 0.5) == bool(r["label"]) for r in rows) / len(rows) for name, p in scorers.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--base", default="google/bert_uncased_L-2_H-128_A-2")
    ap.add_argument("--out", default="models/router")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--eval", default="data/eval/router.jsonl", help="held-out labelled queries; empty to skip")
    a = ap.parse_args()
    random.seed(0)
    torch.manual_seed(0)
    s, t0 = get_settings(), time.perf_counter()
    torch.set_num_threads(cpu_threads(s.torch_threads))
    cache = s.model_cache_dir or None

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(a.base, cache_dir=cache)
    model = AutoModelForSequenceClassification.from_pretrained(a.base, num_labels=2, cache_dir=cache).to(dev)
    rows = [json.loads(x) for x in open(a.data, encoding="utf-8") if x.strip()]
    random.shuffle(rows)
    cut = max(1, int(0.1 * len(rows)))
    val, train = rows[:cut], rows[cut:]
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr)

    def batches(data, shuffle):
        data = random.sample(data, len(data)) if shuffle else data
        for i in range(0, len(data), a.batch):
            part = data[i:i + a.batch]
            enc = tok([r["query"] for r in part], padding=True, truncation=True, max_length=64,
                      return_tensors="pt").to(dev)
            yield enc, torch.tensor([r["label"] for r in part], device=dev)

    for ep in range(a.epochs):
        model.train()
        for enc, y in batches(train, True):
            loss = model(**enc, labels=y).loss
            loss.backward(); opt.step(); opt.zero_grad()
        model.eval()
        ok = 0
        with torch.inference_mode():
            for enc, y in batches(val, False):
                ok += (model(**enc).logits.argmax(-1) == y).sum().item()
        print(f"epoch {ep + 1}/{a.epochs} val acc {ok / len(val):.3f}")
    model.save_pretrained(a.out); tok.save_pretrained(a.out)
    print(f"saved -> {a.out} after {time.perf_counter() - t0:.0f}s")
    if a.eval:
        score = compare(a.out, [json.loads(x) for x in open(a.eval, encoding="utf-8") if x.strip()])
        print("held-out accuracy: " + ", ".join(f"{k} {v:.3f}" for k, v in score.items()))
        print(f"Better than the rules: set ROUTER_MODEL={a.out}" if score["blend"] > score["rules"]
              else "Not better than the rules: leave ROUTER_MODEL empty.")


if __name__ == "__main__":
    main()
