"""End-to-end proof: source response -> observation -> EvidenceRecord -> ER-PCR cell -> score -> recommendation, through the real pipeline.

    python research/metric_evidence/trace.py [epoch_archive.zip]      # from backend/

Reads the DEVELOPMENT registry through connections forced to read-only and refuses the production database. Epoch's results are matched in memory (from
the given archive, or downloaded once), so nothing is written anywhere except results/trace.json next to this file.
"""
import json
import sys
from datetime import datetime, timezone
from collections import Counter
from dataclasses import replace
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

import psycopg
from dotenv import dotenv_values

env = dotenv_values(BACKEND / ".env")
from registry_sync import dev_dsn
url = dev_dsn(env.get("REGISTRY_DEV_DATABASE_URL", ""), env.get("DATABASE_URL", ""))
_connect = psycopg.Connection.connect.__func__


def _read_only(cls, *args, **kwargs):
    connection = _connect(cls, *args, **kwargs)
    connection.read_only = True
    return connection


psycopg.Connection.connect = classmethod(_read_only)
psycopg.connect = psycopg.Connection.connect

from app.core.config import settings
settings.DATABASE_URL, settings.POOL_SOURCE = url, "registry"
settings.CATALOG_PERSISTENCE_ENABLED = settings.REGISTRY_INTELLIGENCE_ENABLED = True
from app.services import model_metrics
from app.services.catalog import registry as catalog_registry
from app.services.model_intel import bridge, capability_registry, discovery_view, epoch, official_docs
from app.services.model_intel.store import RegistryStore
from app.services.routing_engine import pipeline

archive = Path(sys.argv[1]).read_bytes() if len(sys.argv) > 1 else epoch.fetch()
store = RegistryStore(url)
index = store.catalog_index()
results = epoch.parse(archive)
fresh = [{**r, "first_seen_at": None, "last_seen_at": None} for r in epoch.observations(results, index, store.creator_slugs())]
stored = [o for o in store.current_observations() if o["source_id"] != epoch.SOURCE_ID]
RegistryStore.current_observations = lambda self: stored + fresh                   # the rows `registry_sync.py sync epoch_ai` would save

# the prices `registry_sync.py sync official_docs` would save, put on the in-memory catalogue only
documented, _, price_problems = official_docs.collect()
now = datetime.now(timezone.utc)
state = catalog_registry.state()
keys = {f"{m.developer}/{m.model_id}": capability_registry.find_existing(state, m.developer, m.model_id) for m in documented}
applied = capability_registry.apply_documented_prices(state, documented, keys, now)
settings.CATALOG_CACHE_SECONDS = 10 ** 6
catalog_registry._cache.update(models=None)

QUERIES = {"coding": "Write a Python function that parses a CSV file", "math": "Prove that the square root of 2 is irrational"}


def run(query, weights, bridge_on=True):
    settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED, settings.BENCHMARK_EVIDENCE_ENABLED = bridge_on, True
    bridge.reset_cache()
    return pipeline.run(pipeline.PipelineRequest(query=query, weight_overrides=weights), saved_weights=None, user_id=None, observed_loader=lambda i: {},
                        learning_loader=lambda *a: {}, usage_loader=lambda i: {})


def summary(res):
    s = res.selection
    return {"task_type": res.profile.task_type, "selected": s.selected_model_id, "status": s.decision_status, "reason": s.decision_reason, "weight_margin": s.weight_margin,
            "candidates": [{"model_id": c.model_id, "score": c.robust_score, "best_case": c.score_upper, "weights": c.score_weights, "gaps": c.evidence_gaps,
                            "quality": c.utilities.get("quality"), "cost": c.utilities.get("cost"), "reliability": c.utilities.get("reliability"), "task_fit": c.utilities.get("preference_alignment")}
                           for c in res.candidates]}


out = {"official_prices": [{"model_id": m.model_id, "provider": m.provider, **m.price} for m in documented if m.price], "official_price_problems": [p for p in price_problems if "price" in p],
       "prices_applied_in_memory": len(applied), "recommendations": {}, "traces": [], "controlled_change": {}}
for task, query in QUERIES.items():
    for label, weights in (("no_priority", None), ("quality_first", {"quality": 10}), ("cost_first", {"cost": 10}), ("quality_and_cost", {"quality": 5, "cost": 5}), ("reliability_first", {"reliability": 10})):
        out["recommendations"][f"{task}/{label}"] = {"query": query, "without_bridge": summary(run(query, weights, False)), "with_bridge": summary(run(query, weights))}

# three models, coding question, quality priority
res = run(QUERIES["coding"], {"quality": 10})
entries = {e["key"]: e for e in discovery_view.load()}
by_id = {c.model_id: c for c in res.candidates}
records = bridge.merged_store({})
wanted = [m for m in by_id if any(r.scope == "coding" for r in records.get(m, []))][:3]
for model_id in wanted:
    cell = by_id[model_id]
    record = next(r for r in records[model_id] if r.scope == "coding")
    row = next(r for r, why in epoch.assess(fresh) if why is None and r["observation"]["file"] == "mirrorcode.csv"
               and model_id in epoch.offering_ids(r["observation"]["model"], {e.canonical_key: e.offering_ids for e in index}[r["canonical_key"]]))
    shown = next(x for x in entries[row["canonical_key"]]["metrics"]["metrics"]["task_success"]["results"] if x["scope"] == "coding" and x["use"] == "rankable")
    evidence = cell.evidence["quality"]
    out["traces"].append({
        "1_source_response": {k: row["observation"][k] for k in ("benchmark", "model_version", "run_id", "score_column", "score", "scale", "stderr", "evaluated_at", "organization")},
        "2_registry_observation": {k: row[k] for k in ("source_id", "external_id", "canonical_key", "match_status", "match_basis")},
        "3_evidence_record": {k: getattr(record, k) for k in ("metric", "value", "unit", "tier", "model_id", "date", "scope", "plan", "sample_size", "method", "source", "url")},
        "4_model_pool_shows": {k: shown[k] for k in ("scope", "value", "use", "verified_at", "setting", "source")},
        "5_er_pcr_cell": {"utility": evidence.utility, "raw_value": evidence.raw_value, "tier": evidence.tier, "status": evidence.status, "used_in_ranking": evidence.used_in_ranking},
        "6_score": {"weights": cell.score_weights, "task_fit": cell.utilities["preference_alignment"], "quality": cell.utilities["quality"], "score": cell.robust_score,
                    "recomputed": sum(w * (cell.utilities[d] or 0) for d, w in cell.score_weights.items() if d not in cell.evidence_gaps)},
        "7_recommendation": {"selected": res.selection.selected_model_id, "status": res.selection.decision_status, "rank_of_this_model": cell.rank},
        "same_value_everywhere": len({record.value, shown["value"], evidence.raw_value}) == 1})

# one eligible value changes; everything else is fixed
target = wanted[0]
original, real = by_id[target].robust_score, epoch.to_records
for new in (0.10, 0.99):
    epoch.to_records = lambda rows, ids, new=new: {k: [replace(r, value=new) if k == target and r.scope == "coding" else r for r in v] for k, v in real(rows, ids).items()}
    changed = run(QUERIES["coding"], {"quality": 10})
    epoch.to_records = real
    after = {c.model_id: c for c in changed.candidates}
    old_value = next(r.value for r in records[target] if r.scope == "coding")
    weight = after[target].score_weights["quality"]
    out["controlled_change"][f"set to {new}"] = {
        "model": target, "quality_before": old_value, "quality_after": new, "weight": weight, "score_before": original, "score_after": after[target].robust_score,
        "expected_change": weight * (new - old_value), "actual_change": after[target].robust_score - original,
        "other_scores_unchanged": all(after[m].robust_score == c.robust_score for m, c in by_id.items() if m != target),
        "selected_before": res.selection.selected_model_id, "selected_after": changed.selection.selected_model_id}

catalogue = [e for e in entries.values() if e["kind"] == "catalogue"]
active = [e for e in catalogue if e["publication"] != "retired"]
assessed = epoch.assess(fresh)
use = lambda key: dict(Counter(e["metrics"]["metrics"][key]["use"] for e in active))
out["coverage"] = {
    "discovered_active_models": len(active), "retired_models": len(catalogue) - len(active), "executable": sum(e["executable"] for e in active),
    "routing_candidates": sum(e["routing_candidate"] for e in active), "pricing": {k: discovery_view.counts(list(entries.values()))[f"pricing_{k}"] for k in ("free", "paid", "unknown")},
    "epoch": {"results": len(results), "identity": dict(Counter(r["match_status"] for r in fresh)), "models_matched": len({r["canonical_key"] for r in fresh if r["canonical_key"]}),
              "not_evidence_because": dict(Counter("several results" if w.startswith("there are") else w for _, w in assessed if w)), "eligible_results": sum(w is None for _, w in assessed),
              "evidence_records_by_exact_id": sum(len(v) for v in real(fresh, {e.canonical_key: list(e.offering_ids) for e in index}).values()),
              "unmatched_models_listed": sum(e["kind"] == "source_listing" for e in entries.values())},
    "active_models_by_use": {k: use(k) for k in model_metrics.ORDER}}
(Path(__file__).parent / "results").mkdir(exist_ok=True)
(Path(__file__).parent / "results" / "trace.json").write_text(json.dumps(out, indent=1, default=str))

for name, r in out["recommendations"].items():
    a, b = r["without_bridge"], r["with_bridge"]
    print(f"{name:26} {a['task_type']:9} {a['selected']} [{a['status']}]  ->  {b['selected']} [{b['status']}]  " + ("" if a["selected"] == b["selected"] else "CHANGED"))
for t in out["traces"]:
    print(t["3_evidence_record"]["model_id"], t["1_source_response"]["score"], "->", t["3_evidence_record"]["value"], "->", t["4_model_pool_shows"]["value"], "->", t["5_er_pcr_cell"], "->",
          t["6_score"]["score"], round(t["6_score"]["recomputed"], 12), "rank", t["7_recommendation"]["rank_of_this_model"], "same:", t["same_value_everywhere"])
print("official prices:", [(x["model_id"], x["input_per_million"], x["output_per_million"]) for x in out["official_prices"]], out["official_price_problems"])
print("cost cells:", {c["model_id"]: c["cost"] for c in out["recommendations"]["coding/cost_first"]["with_bridge"]["candidates"]})
print(json.dumps(out["controlled_change"], indent=1))
print(json.dumps(out["coverage"], indent=1))
