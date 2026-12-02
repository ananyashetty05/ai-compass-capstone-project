"""Score request understanding on the three label sets, with the rules alone and with the full pipeline.

    python scripts/evaluate_routing.py [--semantic off]

tests/data/heldout_prompts.jsonl is the untouched set (never used for training or fitting); validation_prompts.jsonl was used to fit the ensemble; training prompts are only
reported for completeness. Reports accuracy, the share routed to a clarification, and calibration of the stated confidence.
"""
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = ""
os.environ.setdefault("JWT_SECRET", "evaluation-only-secret-not-used")
from app.core.config import settings  # noqa: E402

settings.POOL_SOURCE = "approved"
if "--semantic" in sys.argv and sys.argv[sys.argv.index("--semantic") + 1] == "off":
    from app.services.routing_engine import semantic
    semantic._state.update(tried=True, model=None)               # simulate the deployment without the optional model
from app.services.routing_engine import ecosystem, understanding  # noqa: E402


def load(p):
    return [json.loads(l) for l in open(BACKEND / p)]


def main() -> int:
    for name, path in (("held-out (unseen)", "tests/data/heldout_prompts.jsonl"), ("validation (used to fit the ensemble)", "tests/data/validation_prompts.jsonl")):
        rows = load(path)
        rules = full = clar = 0
        wrong_conf, right_conf = [], []
        per = {}
        for r in rows:
            sc, _ = ecosystem.rule_scores(r["query"])
            rtop = max(sc, key=lambda c: (sc[c], -ecosystem.CATEGORY_PRIORITY.index(c))) if max(sc.values()) > 0 else "conversational"
            rules += rtop == r["category"]
            p = understanding.analyze(r["query"])
            ok = p.category.category == r["category"]
            full += ok
            clar += p.needs_clarification
            (right_conf if ok else wrong_conf).append(p.classification_confidence)
            per.setdefault(r["category"], [0, 0])
            per[r["category"]][0] += ok
            per[r["category"]][1] += 1
        n = len(rows)
        print(f"{name}: {n} prompts | rules alone {rules}/{n} = {rules / n:.0%} | full pipeline {full}/{n} = {full / n:.0%} | asked to clarify: {clar}")
        print("   per category:", {k: f"{a}/{b}" for k, (a, b) in per.items()})
        if wrong_conf:
            print(f"   mean stated confidence: when right {sum(right_conf) / max(1, len(right_conf)):.2f}, when wrong {sum(wrong_conf) / len(wrong_conf):.2f} ({len(wrong_conf)} wrong)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
