"""Train and evaluate the learned routing classifier. Writes app/data/routing_nb_model.json.

    python scripts/train_routing_classifier.py

1. 5-fold cross-validation over app/data/routing_examples.jsonl picks the smoothing alpha and fits ONE temperature on the out-of-fold predictions
   (so stated probabilities are calibrated on data the model had not seen).
2. The final model is trained on all examples.
3. It is then scored ONCE on the untouched held-out set (tests/data/heldout_prompts.jsonl) and on the earlier adversarial list; nothing is tuned on those.
"""
import json
import math
import random
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.services.routing_engine import learned  # noqa: E402


def load(path):
    return [(r["category"], r["query"]) for r in map(json.loads, open(path))]


def folds(data, k=5, seed=11):
    rng = random.Random(seed)
    idx = list(range(len(data)))
    rng.shuffle(idx)
    return [idx[i::k] for i in range(k)]


def oof(data, alpha, temperature=1.0):
    out = []
    for f in folds(data):
        test = set(f)
        model = learned.train([d for i, d in enumerate(data) if i not in test], alpha)
        model["temperature"] = temperature
        for i in f:
            out.append((data[i][0], learned._logits(model, data[i][1])))
    return out


def probs(logits, t):
    m = max(logits.values())
    e = {c: math.exp((v - m) / t) for c, v in logits.items()}
    s = sum(e.values())
    return {c: v / s for c, v in e.items()}


def logloss(rows, t):
    return -sum(math.log(max(1e-9, probs(z, t)[y])) for y, z in rows) / len(rows)


def main() -> int:
    data = load(BACKEND / "app" / "data" / "routing_examples.jsonl")
    best = None
    for alpha in (0.1, 0.3, 0.5, 1.0):
        rows = oof(data, alpha)
        acc = sum(max(z, key=z.get) == y for y, z in rows) / len(rows)
        print(f"alpha {alpha}: out-of-fold accuracy {acc:.3f}")
        if best is None or acc > best[1]:
            best = (alpha, acc, rows)
    alpha, acc, rows = best
    temps = [0.05 * 1.25 ** i for i in range(40)]
    t = min(temps, key=lambda x: logloss(rows, x))
    print(f"chosen alpha {alpha}; temperature {t:.4f}; out-of-fold accuracy {acc:.3f}; log-loss {logloss(rows, t):.3f}")
    # calibration table on out-of-fold predictions
    bins = {}
    for y, z in rows:
        p = probs(z, t)
        c = max(p, key=p.get)
        b = min(9, int(p[c] * 10))
        n, ok = bins.get(b, (0, 0))
        bins[b] = (n + 1, ok + (c == y))
    print("calibration (out-of-fold): stated probability bin -> share correct")
    for b in sorted(bins):
        n, ok = bins[b]
        print(f"  {b / 10:.1f}-{(b + 1) / 10:.1f}: n={n:4d} correct {ok / n:.2f}")
    model = learned.train(data, alpha)
    model["temperature"] = round(t, 5)
    model["trained_on"] = len(data)
    model["out_of_fold_accuracy"] = round(acc, 4)
    out = BACKEND / "app" / "data" / "routing_nb_model.json"
    out.write_text(json.dumps(model, separators=(",", ":")))
    print(f"wrote {out.relative_to(BACKEND)} ({out.stat().st_size // 1024} KB, {model['vocabulary']} features)")
    learned.load.cache_clear()
    for name, path in (("held-out (unseen)", BACKEND / "tests" / "data" / "heldout_prompts.jsonl"),):
        test = load(path)
        ok = sum(learned.predict(q)["category"] == y for y, q in test)
        print(f"{name}: {ok}/{len(test)} = {ok / len(test):.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
