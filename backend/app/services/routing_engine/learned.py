"""Learned request classifier: which of the seven approved categories a request belongs to.

A small multinomial Naive Bayes over word unigrams and bigrams plus a handful of structural cues (question form, "explain" lead, negation of code, imperative
make/create lead). It is trained from labelled examples (scripts/routing_training_data.py -> app/data/routing_examples.jsonl) by scripts/train_routing_classifier.py and
stored as plain JSON, so it has no dependency, runs in microseconds, is deterministic, and works on Vercel.

What it adds over the phrase rules: it generalises across wording ("my band needs a track", "show me a clip of rain", "why is my app so sluggish") and
it knows that a topic ABOUT a medium is not a request for it. What it does not do: understand meaning. It only recognises word patterns it has seen examples of.

Probabilities are calibrated with a single temperature fitted on out-of-fold predictions, so "0.8" means about 80% of held-out requests with that confidence were right
(see the calibration table printed by the training script). It is still a heuristic, and it is reported as such.
"""
from __future__ import annotations

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

MODEL_PATH = Path(__file__).resolve().parents[2] / "data" / "routing_nb_model.json"
CATEGORIES = ("conversational", "coding", "image", "video", "music_voice", "document_design", "api_models")

_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_WH = {"what", "why", "how", "who", "when", "where", "which", "is", "are", "can", "could", "should", "do", "does", "did", "would", "will"}
_IMPERATIVE = {"make", "create", "generate", "draw", "design", "build", "write", "compose", "produce", "render", "paint", "animate", "sketch", "turn", "put", "set", "add", "fix", "convert", "implement", "develop"}
_EXPLAIN = ("explain", "describe", "teach", "tell me about", "how does", "how do", "how would", "what is", "what are", "what's", "why does", "why do", "give me a short summary")


def _stem(w: str) -> str:
    """Crude suffix stripping so 'animated', 'animate', 'animating' share a feature. Deterministic, no dictionary."""
    for suf in ("ings", "ing", "ers", "er", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> List[str]:
    return [_stem(t) for t in _TOKEN.findall(text.lower())]


def features(text: str) -> List[str]:
    low = text.strip().lower()
    toks = tokens(text)
    feats = set(toks)
    feats.update(f"{a}_{b}" for a, b in zip(toks, toks[1:]))
    words = _TOKEN.findall(low)
    first = words[0] if words else ""
    if "?" in text:
        feats.add("__question__")
    if first in _WH:
        feats.add("__wh_lead__")
    if low.startswith(_EXPLAIN):
        feats.add("__explain_lead__")
    if first in _IMPERATIVE:
        feats.add("__imperative_lead__")
    if re.search(r"\b(?:don'?t|do not|no|without|never)\b[^.?!]{0,25}\b(?:code|coding|script|programming)\b", low):
        feats.add("__negated_code__")
    if re.search(r"\b(?:just|only)\s+(?:explain|describe|tell|list)\b", low):
        feats.add("__explain_only__")
    return sorted(feats)


def train(examples: List[Tuple[str, str]], alpha: float = 0.5) -> Dict:
    """examples: [(category, text)]. Returns a JSON-serialisable model (uniform class priors: the label counts are unbalanced and must not decide the answer)."""
    counts: Dict[str, Dict[str, int]] = {c: {} for c in CATEGORIES}
    docs = {c: 0 for c in CATEGORIES}
    vocab: Dict[str, int] = {}
    for cat, text in examples:
        docs[cat] += 1
        for f in features(text):
            counts[cat][f] = counts[cat].get(f, 0) + 1
            vocab[f] = vocab.get(f, 0) + 1
    keep = {f for f, n in vocab.items() if n >= 2}                        # a feature seen once is memorisation, not evidence
    v = len(keep)
    logp: Dict[str, Dict[str, float]] = {}
    default: Dict[str, float] = {}
    for c in CATEGORIES:
        total = sum(n for f, n in counts[c].items() if f in keep) + alpha * v
        logp[c] = {f: round(math.log((counts[c].get(f, 0) + alpha) / total), 5) for f in keep}
        default[c] = round(math.log(alpha / total), 5)
    return {"version": 1, "categories": list(CATEGORIES), "alpha": alpha, "docs": docs, "vocabulary": v, "temperature": 1.0, "logp": logp, "default": default}


def _logits(model: Dict, text: str) -> Dict[str, float]:
    feats = [f for f in features(text) if f in model["logp"][model["categories"][0]]]
    n = max(1, len(feats))
    out = {}
    for c in model["categories"]:
        lp = model["logp"][c]
        # Only features the model knows contribute; unknown words carry no evidence for any class. Mean log-likelihood keeps long and short prompts comparable.
        out[c] = sum(lp[f] for f in feats) / math.sqrt(n)
    return out


def probabilities(model: Dict, text: str) -> Dict[str, float]:
    z = _logits(model, text)
    t = float(model.get("temperature", 1.0))
    m = max(z.values())
    e = {c: math.exp((z[c] - m) / t) for c in z}
    s = sum(e.values())
    return {c: e[c] / s for c in e}


def known_feature_share(model: Dict, text: str) -> float:
    """Share of the request's features the model has ever seen. Near 0 means the request is unlike anything it was trained on."""
    fs = features(text)
    return sum(1 for f in fs if f in model["logp"][model["categories"][0]]) / max(1, len(fs))


@lru_cache(maxsize=1)
def load() -> Optional[Dict]:
    try:
        return json.loads(MODEL_PATH.read_text())
    except (OSError, ValueError):
        return None


def predict(text: str) -> Optional[Dict]:
    """{category, probability, probabilities, margin, known_share} or None when no trained model file is present (the rules then run alone)."""
    model = load()
    if model is None or not text.strip():
        return None
    p = probabilities(model, text)
    ranked = sorted(p.items(), key=lambda kv: -kv[1])
    return {"category": ranked[0][0], "probability": round(ranked[0][1], 4), "runner_up": ranked[1][0], "margin": round(ranked[0][1] - ranked[1][1], 4),
            "probabilities": {c: round(v, 4) for c, v in p.items()}, "known_share": round(known_feature_share(model, text), 3)}
