"""Fit the ensemble's weights, rule scale, temperature and thresholds on the VALIDATION set (tests/data/validation_prompts.jsonl) and write app/data/routing_ensemble.json.

The held-out set (tests/data/heldout_prompts.jsonl) is NOT read here. Run scripts/evaluate_routing.py afterwards for the single honest score.
Two configurations are fitted: with the semantic voter and without it (what runs when the optional model is not installed).
"""
import itertools
import json
import math
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.services.routing_engine import ecosystem, ensemble, learned, semantic  # noqa: E402


def load(p):
    return [(r["category"], r["query"]) for r in map(json.loads, open(p))]


def prepare(rows):
    return [(y, ecosystem.rule_scores(q)[0], learned.predict(q), semantic.predict(q)) for y, q in rows]


def score(prep, cfg):
    ll, ok = 0.0, 0
    for y, rs, nb, sem in prep:
        p = ensemble.combine(rs, nb, sem, cfg)
        ok += max(p, key=p.get) == y
        ll -= math.log(max(1e-9, p[y]))
    return ok / len(prep), ll / len(prep)


def fit(prep, use_sem):
    best = None
    # Regularised search: with only a few dozen validation prompts an unconstrained fit would chase noise. The learned classifier is the weakest single voter (it
    # recognises word patterns only), so its weight may not exceed half the semantic weight; without the semantic voter it simply gets the grid below.
    grid = itertools.product((0.5, 1.0, 2.0), (0.25, 0.5, 1.0), ((1.0, 1.5, 2.0) if use_sem else (0.0,)), (0.5, 1.0, 2.0))
    for w_r, w_nb, w_s, scale in grid:
        if use_sem and w_nb > 0.5 * w_s:
            continue
        cfg = {"w_rules": w_r, "w_nb": w_nb, "w_sem": w_s, "rule_scale": scale, "temperature": 1.0}
        acc, ll = score(prep, cfg)
        key = (round(acc, 4), -ll)
        if best is None or key > best[0]:
            best = (key, cfg)
    cfg = dict(best[1])
    cfg["temperature"] = min((0.5 * 1.2 ** i for i in range(25)), key=lambda t: score(prep, {**cfg, "temperature": t})[1])
    return cfg


def thresholds(prep, cfg):
    """clarify_below: the lowest probability above which the validation accuracy is at least 0.90 on what remains; override_above: where the ensemble is right >= 0.85 when it
    disagrees with the rules' own pick."""
    rows = []
    for y, rs, nb, sem in prep:
        p = ensemble.combine(rs, nb, sem, cfg)
        top = max(p, key=p.get)
        rules_top = max(rs, key=rs.get) if max(rs.values()) > 0 else None
        rows.append((p[top], top == y, rules_top))
    cand = [round(0.30 + 0.05 * i, 2) for i in range(13)]
    clar = next((t for t in cand if (lambda kept: kept and sum(k[1] for k in kept) / len(kept) >= 0.90)([r for r in rows if r[0] >= t])), cand[-1])
    dis = [r for r in rows if r[2] is not None]
    over = next((t for t in cand if (lambda kept: len(kept) >= 3 and sum(k[1] for k in kept) / len(kept) >= 0.85)([r for r in dis if r[0] >= t])), 0.60)
    return clar, over


def main() -> int:
    val = load(BACKEND / "tests" / "data" / "validation_prompts.jsonl")
    prep = prepare(val)
    out = {}
    base = sum(max(rs, key=rs.get) == y for y, rs, _, _ in prep if max(rs.values()) > 0)
    print(f"validation prompts: {len(val)}; rules alone correct where they fire: {base} of {sum(1 for _, rs, _, _ in prep if max(rs.values()) > 0)}")
    for name, use_sem in (("with_semantic", semantic.available()), ("without_semantic", False)):
        if name == "with_semantic" and not use_sem:
            out[name] = ensemble.DEFAULT[name]
            continue
        p = prep if use_sem else [(y, rs, nb, None) for y, rs, nb, _ in prep]
        cfg = fit(p, use_sem)
        clar, over = thresholds(p, cfg)
        cfg.update(clarify_below=clar, override_above=over)
        acc, ll = score(p, cfg)
        print(f"{name}: {cfg}  validation accuracy {acc:.3f} log-loss {ll:.3f}")
        out[name] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in cfg.items()}
    (BACKEND / "app" / "data" / "routing_ensemble.json").write_text(json.dumps(out, indent=1))
    ensemble.config.cache_clear()
    return 0


if __name__ == "__main__":
    sys.exit(main())
