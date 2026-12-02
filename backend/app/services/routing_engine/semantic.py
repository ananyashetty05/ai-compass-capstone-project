"""Optional semantic voter: nearest-neighbour classification of a request in a small static-embedding space.

A static embedding model (minishlab/potion-base-8M, about 30 MB, no GPU, no network at request time) turns a request into a 256-number vector. The request is compared
with the embedded labelled training examples (app/data/routing_examples.jsonl); the k nearest examples vote for their category, weighted by similarity. Because
similar WORDS and similar MEANINGS map to nearby vectors, "my band needs a track" lands near "I need a track for my demo" although they share no phrase rule.

It is OPTIONAL: it needs the `model2vec` package and the model directory written by scripts/fetch_semantic_model.py. When either is absent, ``predict`` returns None and the
rules and the learned classifier decide alone. It does not call any service and is deterministic.
"""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Dict, List, Optional

DATA = Path(__file__).resolve().parents[2] / "data"
MODEL_DIR = DATA / "semantic_model"
EXAMPLES = DATA / "routing_examples.jsonl"
K = 9
BETA = 10.0                      # similarity sharpness of the vote; the ensemble fits its own calibration on top of this

_lock = threading.Lock()
_state: Dict[str, object] = {"tried": False, "model": None, "matrix": None, "labels": None, "np": None}


def _load() -> bool:
    with _lock:
        if _state["tried"]:
            return _state["model"] is not None
        _state["tried"] = True
        if not MODEL_DIR.is_dir() or not EXAMPLES.is_file():
            return False
        try:
            import numpy as np                                    # optional dependencies: imported only here
            from model2vec import StaticModel
            model = StaticModel.from_pretrained(str(MODEL_DIR))
            rows = [json.loads(line) for line in EXAMPLES.read_text().splitlines() if line.strip()]
            emb = model.encode([r["query"] for r in rows])
            emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
        except Exception:                                         # a missing or broken optional layer must never break routing
            return False
        _state.update(model=model, matrix=emb, labels=[r["category"] for r in rows], np=np)
        return True


def available() -> bool:
    return _load()


def predict(text: str) -> Optional[Dict]:
    """{category, probability, probabilities, margin, nearest} or None when the semantic layer is not installed."""
    if not text.strip() or not _load():
        return None
    np = _state["np"]
    v = _state["model"].encode([text])                           # type: ignore[union-attr]
    v = v / max(1e-9, float(np.linalg.norm(v)))                  # type: ignore[union-attr]
    sims = (_state["matrix"] @ v[0])                             # type: ignore[index,operator]
    idx = np.argsort(-sims)[:K]                                  # type: ignore[union-attr]
    votes: Dict[str, float] = {}
    labels: List[str] = _state["labels"]                         # type: ignore[assignment]
    for i in idx:
        votes[labels[i]] = votes.get(labels[i], 0.0) + math.exp(BETA * float(sims[i]))
    total = sum(votes.values())
    probs = {c: votes.get(c, 0.0) / total for c in set(labels)}
    ranked = sorted(probs.items(), key=lambda kv: -kv[1])
    return {"category": ranked[0][0], "probability": round(ranked[0][1], 4), "margin": round(ranked[0][1] - (ranked[1][1] if len(ranked) > 1 else 0.0), 4),
            "probabilities": {c: round(p, 4) for c, p in probs.items()}, "nearest_similarity": round(float(sims[idx[0]]), 3)}
