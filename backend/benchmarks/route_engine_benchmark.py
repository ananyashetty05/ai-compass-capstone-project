"""Route Query Engine benchmark: the PRODUCTION path (approved ecosystem pool, real committed evidence), not a side catalogue.

(The earlier version of this file injected its own list of legacy 'inference model' entries through ``catalog_loader`` and so never exercised the approved pool,
the category stage or the evidence store that the live endpoint uses; every strategy reported "no pick". That defect is why it was replaced.)

For every labelled scenario in ``benchmarks/scenarios.py`` (>= 10 per approved category) it runs ``pipeline.run`` exactly as the endpoint does and measures:

  classification accuracy      resolved category and primary intent against the labelled, acceptable readings
  constraint violations        a ranked candidate that breaks a stated hard limit (checked independently of the filter, from the exclusion codes and the request)
  invalid capability picks     a ranked candidate that does not serve the resolved category, lacks a required capability, or is retired
  missing-evidence failures    a candidate credited for an objective whose evidence is unknown
  determinism                  two runs must rank identically
  winner concentration         how many scenarios each product wins, and how many leaders are tied (reported, never targeted)
  latency                      wall time per request

No winner is labelled and nothing here measures answer quality: product quality for most tasks is UNKNOWN in the evidence set, and the report says so.

Usage:  python -m benchmarks.route_engine_benchmark [--json out.json]     (from backend/; no database, no network)
"""
import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from typing import Any, Dict, List

os.environ.setdefault("JWT_SECRET", "benchmark-only-secret-not-used")


def _configure() -> None:
    os.environ["DATABASE_URL"] = ""                       # snapshot evidence only: the benchmark never connects to a database
    os.environ["CATALOG_PERSISTENCE_ENABLED"] = "false"
    from app.core.config import settings
    settings.POOL_SOURCE = "approved"
    settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = True
    settings.BENCHMARK_EVIDENCE_ENABLED = True


def _run_once(query: str, constraints: Dict[str, Any]):
    from app.services.routing_engine import pipeline
    req = pipeline.PipelineRequest(query=query, optimization_mode="disabled", **constraints)
    return pipeline.run(req, saved_weights=None, user_id=None, observed_loader=lambda ids: {}, learning_loader=lambda u, ids: {})


def run() -> Dict[str, Any]:
    _configure()
    from app.services.routing_engine import ecosystem, filtering
    from benchmarks.scenarios import SCENARIOS

    rows: List[Dict[str, Any]] = []
    times: List[float] = []
    wins: Counter = Counter()
    per_cat: Dict[str, Counter] = {}
    stats = Counter()
    for sc in SCENARIOS:
        t0 = time.perf_counter()
        a = _run_once(sc["query"], sc["constraints"])
        times.append((time.perf_counter() - t0) * 1000)
        b = _run_once(sc["query"], sc["constraints"])
        p = a.profile
        cat_ok = p.category.category == sc["category"]
        intent_ok = p.primary_intent in sc["intents"]
        stats["scenarios"] += 1
        stats["category_correct"] += cat_ok
        stats["intent_correct"] += intent_ok
        stats["both_correct"] += cat_ok and intent_ok
        same = [(c.model_id, c.robust_score) for c in a.candidates] == [(c.model_id, c.robust_score) for c in b.candidates]
        stats["deterministic"] += same
        violations, invalid, missing = [], [], []
        c = sc["constraints"]
        for cand in a.candidates:
            m = a.model_lookup[cand.model_id]
            if not ecosystem.serves(m, p.category.category) or m.lifecycle_status == "retired":
                invalid.append(cand.model_id)
            if p.category.required_subtype and not ecosystem.subtype_ok(m, p.category.required_subtype):
                invalid.append(cand.model_id)
            if p.category.required_features and not ecosystem.supports_any_feature(m, p.category.features, p.category.required_features):
                invalid.append(cand.model_id)
            for need in p.required_capabilities:
                if need in filtering.ENFORCED_CAPABILITIES and need not in (m.capabilities or []):      # medium / model-type capabilities; skill tags ride on the category
                    invalid.append(cand.model_id)
            if c.get("max_cost") is not None or c.get("max_latency") is not None or c.get("privacy_requirement") or c.get("min_quality") is not None:
                # every one of these limits requires published evidence the pool does not have, so ANY ranked candidate would be an unverified pass
                violations.append(cand.model_id)
            for dim, u in cand.utilities.items():
                if u is None and cand.contributions.get(dim, 0.0) != 0.0:
                    missing.append((cand.model_id, dim))
        stats["constraint_violations"] += len(violations)
        stats["invalid_capability_picks"] += len(set(invalid))
        stats["missing_evidence_failures"] += len(missing)
        top = a.candidates[0].robust_score if a.candidates else None
        tied = sum(1 for x in a.candidates if top is not None and abs(x.robust_score - top) < 1e-9)
        stats["tied_leaders"] += tied > 1
        stats["no_eligible"] += not a.candidates
        stats["needs_clarification"] += a.selection.status == "needs_clarification"
        sel = a.selection.selected_model_id
        if sel:
            wins[sel] += 1
            per_cat.setdefault(sc["category"], Counter())[sel] += 1
        rows.append({"query": sc["query"][:80], "expected_category": sc["category"], "category": p.category.category, "intent": p.primary_intent, "ok": cat_ok and intent_ok,
                     "eligible": len(a.candidates), "selected": sel, "status": a.selection.decision_status, "tied_leaders": tied, "exclusion_codes": sorted({e.code for e in a.exclusions}),
                     "constraints": c, "deterministic": same})
    n = stats["scenarios"]
    return {
        "production_path": True, "pool": "approved_ecosystem", "scenarios": n,
        "classification": {"category_accuracy": round(stats["category_correct"] / n, 3), "intent_accuracy": round(stats["intent_correct"] / n, 3), "both": round(stats["both_correct"] / n, 3)},
        "constraint_violations": stats["constraint_violations"], "invalid_capability_picks": stats["invalid_capability_picks"], "missing_evidence_failures": stats["missing_evidence_failures"],
        "determinism": f"{stats['deterministic']}/{n}", "tied_leader_scenarios": stats["tied_leaders"], "no_eligible_candidate_scenarios": stats["no_eligible"],
        "needs_clarification_scenarios": stats["needs_clarification"],
        "winners": dict(wins.most_common()), "winners_by_category": {k: dict(v.most_common()) for k, v in per_cat.items()},
        "latency_ms": {"mean": round(statistics.mean(times), 1), "p95": round(sorted(times)[int(0.95 * (len(times) - 1))], 1), "max": round(max(times), 1)},
        "rows": rows,
        "not_measured": ["answer quality of any recommended product", "real latency or spend", "user satisfaction"],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", help="write the full result to this path")
    args = ap.parse_args(argv)
    r = run()
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=2, default=str)
    print(f"Production path, approved pool: {r['scenarios']} scenarios")
    print(f"classification: {r['classification']}")
    print(f"constraint violations: {r['constraint_violations']}   invalid capability picks: {r['invalid_capability_picks']}   missing-evidence failures: {r['missing_evidence_failures']}")
    print(f"determinism: {r['determinism']}   tied leaders in {r['tied_leader_scenarios']} scenarios   no eligible candidate in {r['no_eligible_candidate_scenarios']}   needs clarification in {r['needs_clarification_scenarios']}")
    print(f"winners: {r['winners']}")
    print(f"latency per request (ms): {r['latency_ms']}")
    for row in r["rows"]:
        if not row["ok"]:
            print("  MISS:", row["expected_category"], "->", row["category"], row["intent"], "|", row["query"])
    print("\nNot measured: " + "; ".join(r["not_measured"]))
    return 0 if r["classification"]["both"] >= 0.95 and r["constraint_violations"] == 0 and r["invalid_capability_picks"] == 0 and r["missing_evidence_failures"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
