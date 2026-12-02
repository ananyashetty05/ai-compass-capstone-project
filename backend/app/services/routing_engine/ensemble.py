"""Category decision by three independent voters: the phrase rules, the learned classifier and (when installed) the semantic nearest-neighbour layer.

Why three: the rules are exact and explainable when a phrase fires but know nothing about paraphrase; the learned classifier and the semantic layer generalise across wording
but can be wrong without a phrase to anchor them. Combining them (a weighted product of their probabilities) lets agreement carry weight and lets any one of them be outvoted.

The weights, the rule score scale and the calibration temperature are FITTED on a labelled validation set by scripts/fit_routing_ensemble.py and stored in
app/data/routing_ensemble.json. The held-out set is never used to fit anything. When a voter is unavailable (no semantic model installed) a separately fitted
configuration without it is used, so the system degrades to a measured, not an improvised, behaviour.

The output probability is calibrated on the validation set and is still a heuristic. Below the stored clarification threshold the router asks instead of guessing.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from app.services.routing_engine import ecosystem, learned, semantic

CONFIG_PATH = Path(__file__).resolve().parents[2] / "data" / "routing_ensemble.json"
EPS = 1e-4
DEFAULT = {"with_semantic": {"w_rules": 1.0, "w_nb": 1.0, "w_sem": 1.0, "rule_scale": 1.0, "temperature": 1.0, "clarify_below": 0.45, "override_above": 0.60},
           "without_semantic": {"w_rules": 1.0, "w_nb": 1.0, "w_sem": 0.0, "rule_scale": 1.0, "temperature": 1.0, "clarify_below": 0.45, "override_above": 0.60}}


@lru_cache(maxsize=1)
def config() -> Dict:
    try:
        return json.loads(CONFIG_PATH.read_text())
    except (OSError, ValueError):
        return DEFAULT


def _softmax(scores: Dict[str, float], scale: float) -> Dict[str, float]:
    m = max(scores.values())
    e = {c: math.exp(scale * (v - m)) for c, v in scores.items()}
    s = sum(e.values())
    return {c: v / s for c, v in e.items()}


def combine(rule_score: Dict[str, float], nb: Optional[Dict], sem: Optional[Dict], cfg: Dict) -> Dict[str, float]:
    cats = list(ecosystem.CATEGORIES)
    logp = {c: 0.0 for c in cats}
    voters = {"rules": _softmax({c: rule_score.get(c, 0.0) for c in cats}, cfg["rule_scale"]), "nb": nb["probabilities"] if nb else None, "sem": sem["probabilities"] if sem else None}
    weights = {"rules": cfg["w_rules"], "nb": cfg["w_nb"], "sem": cfg["w_sem"]}
    for name, dist in voters.items():
        if dist is None or weights[name] == 0:
            continue
        for c in cats:
            logp[c] += weights[name] * math.log(dist.get(c, 0.0) + EPS)
    t = cfg.get("temperature", 1.0)
    m = max(logp.values())
    e = {c: math.exp((v - m) / t) for c, v in logp.items()}
    s = sum(e.values())
    return {c: e[c] / s for c in cats}


def decide(text: str, rule_score: Optional[Dict[str, float]] = None, exclude: Optional[List[str]] = None) -> Dict:
    """{category, probability, margin, probabilities, voters, agreement, configuration, clarify, override_ok}.

    ``clarify``: the combined probability is below the fitted threshold, so the request is too uncertain to route silently.
    ``override_ok``: the combined opinion is confident enough to overrule the rules' own pick when they disagree."""
    cfg_all = config()
    nb = learned.predict(text)
    sem = semantic.predict(text)
    name = "with_semantic" if sem is not None else "without_semantic"
    cfg = cfg_all[name]
    scores = rule_score if rule_score is not None else ecosystem.rule_scores(text)[0]
    probs = combine(scores, nb, sem, cfg)
    if exclude:
        # a veto from the phrase rules' guards (e.g. "write a SCRIPT for a video" asks for text, so no media category may win) removes those categories and renormalises
        left = {c: p for c, p in probs.items() if c not in exclude}
        total = sum(left.values()) or 1.0
        probs = {c: left.get(c, 0.0) / total for c in probs}
    ranked = sorted(probs.items(), key=lambda kv: -kv[1])
    top, p1 = ranked[0]
    margin = p1 - ranked[1][1]
    rules_top = max(scores, key=lambda c: (scores[c], -ecosystem.CATEGORY_PRIORITY.index(c))) if max(scores.values()) > 0 else None
    picks = {"rules": rules_top, "nb": nb["category"] if nb else None, "sem": sem["category"] if sem else None}
    active = [v for v in picks.values() if v is not None]
    agreement = sum(1 for v in active if v == top)
    return {"category": top, "probability": round(p1, 4), "margin": round(margin, 4), "probabilities": {c: round(v, 4) for c, v in probs.items()},
            "voters": picks, "agreement": f"{agreement} of {len(active)} voters", "configuration": name,
            "clarify": p1 < cfg["clarify_below"], "override_ok": p1 >= cfg["override_above"]}
