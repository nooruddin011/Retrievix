"""Build training data from your docs (no labels needed).

Outputs (JSONL):
  pairs.jsonl  : {"query","positive"}  -> train_dense.py / train_sparse.py
  router.jsonl : {"query","label"}     -> train_router.py   (1 = identifier lookup, 0 = conceptual)

Default queries are heuristic (identifiers mined from chunks + heading-derived questions).
Pass --llm to also have a hosted model write natural paraphrases per chunk (needs GROQ_API_KEY or
GEMINI_API_KEY, and spends one free-tier call per chunk).
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from ahsr.agent.providers import AllTargetsFailed, ProviderChain, build_chain
from ahsr.config import get_settings
from ahsr.ingestion.ingest import load_chunks
from ahsr.router.heuristic import PATTERNS

ID_TEMPLATES = ["{x}", "{x}", "what does {x} mean", "{x} usage", "{x} not working", "fix {x}"]
CONCEPT_TEMPLATES = ["how do I {h}", "{h}", "what is the way to {h}", "help with {h}", "{h} not working"]


# Building blocks for extra router examples. A small corpus alone gives too few to train on.
_NOUNS = ["webhook", "invoice", "token", "cache", "session", "deploy", "queue", "schema", "bucket", "worker", "proxy", "index"]
_VERBS = ["create", "delete", "rotate", "list", "retry", "sync", "update", "fetch", "validate", "cancel"]
_THINGS = ["my subscription", "the dashboard", "a backup", "two accounts", "my data", "the mobile app", "email alerts",
           "a report", "team permissions", "the staging site", "old files", "my password", "a scheduled task", "the login page"]
_ACTIONS = ["change", "remove", "share", "speed up", "pause", "export", "set up", "recover", "move", "protect", "rename", "test"]
_ASK = ["how do I {a} {t}", "what is the best way to {a} {t}", "{a} {t}", "why can't I {a} {t}", "can I {a} {t} later",
        "is it possible to {a} {t}", "{t} stopped working", "what happens if I {a} {t}", "problem with {t}",
        "{t} is slow today", "help me {a} {t}", "do I need to {a} {t} every month"]


def synthetic_router(n: int, rng: random.Random) -> list[dict]:
    """``n`` balanced examples in the shapes developers type: exact tokens versus plain-language questions."""
    def ident() -> str:
        a, b, v = rng.choice(_NOUNS), rng.choice(_NOUNS), rng.choice(_VERBS)
        return rng.choice([
            lambda: f"ERR_0x{rng.randrange(4096, 65535):X}", lambda: f"E{rng.randrange(100, 9999):04d}",
            lambda: f"{a}_{b}_{v}".upper(), lambda: f"--{v}-{a}", lambda: f"-{rng.choice('XDPe')}{a}",
            lambda: f"{v}_{a}", lambda: f"client.{a}s.{v}(id)", lambda: f"{a}{b.title()}{v.title()}",
            lambda: f"{a.title()}{rng.choice(['Error', 'Exception', 'NotFound', 'Timeout'])}",
            lambda: f"{a}.{rng.choice(['yml', 'conf', 'json', 'toml'])}", lambda: f"/v{rng.randrange(1, 4)}/{a}s/{b}",
            lambda: f"HTTP {rng.choice([400, 401, 403, 404, 409, 422, 429, 500, 502, 503])}",
            lambda: f"{a}ctl {v} {b}", lambda: f"exit code {rng.randrange(1, 255)}", lambda: f"X-{a.title()}-Id",
        ])()
    rows = []
    for i in range(n):
        if i % 2:
            q = rng.choice([*ID_TEMPLATES, "{x}", "where is {x} set", "{x} failed"]).format(x=ident())
        else:
            q = rng.choice(_ASK).format(a=rng.choice(_ACTIONS), t=rng.choice(_THINGS))
        rows.append({"query": q, "label": i % 2})
    return rows


def mine_identifiers(text: str) -> set[str]:
    found: set[str] = set()
    for name, pat, _ in PATTERNS:
        if name in ("error_code", "cli_flag", "snake_case", "dotted_path"):
            found |= {m.group(0) for m in pat.finditer(text) if len(m.group(0)) > 3}
    return found


def llm_queries(chain: ProviderChain, chunk_text: str, n: int = 3) -> list[str]:
    text, _ = chain.complete(
        "You write search queries for a documentation search engine. Output ONLY a JSON array of strings.",
        f"Write {n} different questions a developer might type into a search box that this documentation "
        f"passage answers. Do NOT reuse the passage's exact headings or identifiers; paraphrase the intent."
        f"\n\n{chunk_text[:1500]}", 600, json_mode=True)
    m = re.search(r"\[.*\]", text, re.S)
    try:
        arr = json.loads(m.group(0)) if m else []
    except ValueError:
        return []
    return [q.strip() for q in arr if isinstance(q, str) and q.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", default="data/docs")
    ap.add_argument("--out", default="data/train")
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--router-synthetic", type=int, default=1200, help="extra generated router examples")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    random.seed(a.seed)
    chain = build_chain(get_settings()) if a.llm else None
    if a.llm and chain is None:
        ap.error("--llm needs GROQ_API_KEY or GEMINI_API_KEY")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pairs, router = [], []
    for c in load_chunks(a.docs):
        heading = c.metadata["section"].split(" > ")[-1]
        h = re.sub(r"^[A-Z_0-9x]+:\s*", "", heading).lower()
        if not mine_identifiers(heading) and not re.search(r"[A-Z_]{3}|\d", heading):   # skip identifier headings
            q = random.choice(CONCEPT_TEMPLATES).format(h=h)
            pairs.append({"query": q, "positive": c.text})
            router.append({"query": q, "label": 0})
        for x in random.sample(sorted(mine_identifiers(c.text)), k=min(3, len(mine_identifiers(c.text)))):
            q = random.choice(ID_TEMPLATES).format(x=x)
            pairs.append({"query": q, "positive": c.text})
            router.append({"query": q, "label": 1})
        if chain:
            try:
                written = llm_queries(chain, c.text)
            except AllTargetsFailed:
                print("free quota used up: continuing without more paraphrases")
                written, chain = [], None
            for q in written:
                pairs.append({"query": q, "positive": c.text})
                router.append({"query": q, "label": 0})
    router += synthetic_router(a.router_synthetic, random.Random(a.seed))
    for name, rows in (("pairs.jsonl", pairs), ("router.jsonl", router)):
        (out / name).write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    print(f"wrote {len(pairs)} pairs and {len(router)} router examples to {out}/")


if __name__ == "__main__":
    main()
