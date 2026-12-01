"""Evaluate the FROZEN ER-PCR implementation on the imported evidence, using queries that did not inform it.

    python -m research.benchmarks.evaluate

ER-PCR's own `filter_candidates`, `score_candidates` and `select` make every decision here; this file only builds inputs and counts outputs.

Two stages are reported separately. FILTER: what the unchanged candidate filter does with these models for the held-out questions. RANKING: scoring and
selection over one fixed candidate set. The ranking stage skips the filter, because for a plain question the filter admits a developer-API model only with
documented general-purpose evidence, which these entries do not have; the filter's own result is reported next to it, never hidden. Hard-constraint checks
run the full filter on a request that says an application is being built, where developer-API models are admitted.

Kinds of result, kept apart in the output:
  property     how the algorithm behaves (coverage, constraints, preferences, stability, determinism, runtime). Says nothing about being right.
  historical   how the chosen model did on held-out questions of the SAME benchmark, under that benchmark's scoring, recorded in 2025.
  transfer     whether the evidence ranking agrees with a DIFFERENT benchmark of a related kind.
No expert judgement of recommendations exists, so nothing here shows that recommendations are good for real users.
"""
from __future__ import annotations

import itertools
import json
import math
import platform
import random
import statistics
import subprocess
import time
from collections import Counter
from datetime import date
from pathlib import Path

from app.schemas.model import ModelMetadata
from app.services import benchmark_evidence
from app.services.routing_engine import filtering, preferences, scoring, understanding
from app.services.routing_engine.evidence import EvidenceRecord
from research.benchmarks import splits
from research.benchmarks.catalogue import GENERATED, SNAPSHOT
from research.benchmarks.common import SPLIT_SEED, loose_hash, query_hash
from research.benchmarks.manifest import EVALUATION, PROCESSED

OUT = Path(__file__).resolve().parents[1] / "results" / "benchmark_integration"
TODAY = date(2026, 12, 1)                       # fixed so a re-run gives the same tiers; the evidence run dates are in 2025
EARLIER = date(2025, 12, 1)                     # the same evidence while still fresh
SEED = 20261201
TRANSFER_NOTE = {"arenahard_coding": "different benchmark; answers are judged by a model", "swe-bench": "different benchmark; multi-step repository repair",
                 "aime": "different maths benchmark with few questions", "arenahard_math": "different benchmark; answers are judged by a model"}
PROFILES = {"default": None, "quality_first": {"quality": 10}, "cost_first": {"cost": 10}, "quality_and_cost": {"quality": 5, "cost": 5},
            "all_objectives": {"quality": 5, "cost": 5, "latency": 5, "reliability": 5, "risk": 5}}
TRANSFER = {"coding": ["arenahard_coding", "swe-bench"], "math": ["aime", "arenahard_math"]}
BOOTSTRAP_RECORDS, BOOTSTRAP_CI, DROP_DRAWS = 200, 2000, 200


def candidates(model_ids: list) -> list:
    """The same candidate set for every method. Only recorded facts are filled in: an id and a current list price. Everything else is unknown.
    The three text capability tags let a text request pass the capability filter; they are an assumption of this experiment, not registry data."""
    catalogue = json.loads(SNAPSHOT.read_text())["models"]
    out = []
    for model_id in sorted(model_ids):
        price = next(m["list_prices"][model_id] for m in catalogue if model_id in m["list_prices"])
        out.append(ModelMetadata(
            model_id=model_id, model_name=model_id, provider="OpenRouter", capabilities=["general", "coding", "reasoning"], supported_domains=["general"],
            supported_tasks=["coding", "reasoning", "qa", "analysis", "math"], estimated_quality=None, estimated_cost=None, estimated_latency=None,
            reliability=None, risk_level=None, context_window=128000, cost_per_1k_tokens=price["input_per_million"] / 1000, avg_latency_seconds=0, active=True,
            source="catalogue_snapshot", entry_type="inference_model", adapter_compatible=True, modalities=["text"], modality="text",
            input_price_per_million=price["input_per_million"], output_price_per_million=price["output_per_million"], data_handling_status="unknown",
            metric_provenance={"pricing": "aggregator_reported"}, metric_dates={"pricing": price["retrieved_at"]}))
    return out


BUILDER_REQUEST = {"coding": "I am building an app. Write a Python function that parses a CSV file", "math": "I am building an app. Solve the equation 3x + 5 = 20 for x"}


def decide(models, profile, weights, store, today=TODAY, filtered=False, **constraints):
    resolved = preferences.resolve(profile, weight_overrides=weights, **constraints)
    passing, excluded = filtering.filter_candidates(models, profile, resolved) if filtered else (list(models), [])
    rows = []
    if passing:
        rows, _ = scoring.score_candidates(passing, profile, resolved, evidence_store=store, today=today)
    return rows, scoring.select(rows, resolved, profile), excluded


def ci(values: list, rng: random.Random) -> list:
    if not values:
        return [None, None]
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOTSTRAP_CI))
    return [round(means[int(0.025 * BOOTSTRAP_CI)], 4), round(means[int(0.975 * BOOTSTRAP_CI) - 1], 4)]


def kendall(a: dict, b: dict):
    keys = sorted(set(a) & set(b))
    pairs = list(itertools.combinations(keys, 2))
    if not pairs:
        return None
    sign = lambda x: (x > 0) - (x < 0)
    concordant = sum(sign(a[i] - a[j]) * sign(b[i] - b[j]) for i, j in pairs)
    ties_a, ties_b = sum(a[i] == a[j] for i, j in pairs), sum(b[i] == b[j] for i, j in pairs)
    denominator = math.sqrt((len(pairs) - ties_a) * (len(pairs) - ties_b))
    return {"tau_b": round(concordant / denominator, 3) if denominator else None, "models": len(keys), "pairs": len(pairs)}


def heldout(scope: str, source: dict, model_of: dict, used: dict):
    """Held-out questions of the evidence benchmark that every candidate answered, with their text. Any question that informed evidence is removed."""
    obs = splits.load(source["dataset"])
    rows = obs[(obs.config == source["config"]) & (obs.benchmark == source["benchmark"]) & (obs.partition == "heldout") & obs.model.isin(model_of)]
    strict, loose = set(used[scope]["strict"]), set(used[scope]["loose"])
    every_strict = {h for v in used.values() for h in v["strict"]}
    every_loose = {h for v in used.values() for h in v["loose"]}
    leaked = rows[rows.query_hash.isin(every_strict) | rows.loose_hash.isin(every_loose)]
    rows = rows[~rows.index.isin(leaked.index)]
    table = rows.pivot_table(index="query_hash", columns="model", values="score").reindex(columns=sorted(model_of)).dropna()
    table.columns = [model_of[c] for c in table.columns]
    texts = {}
    for path in sorted((PROCESSED / "llmrouterbench" / "bench-release" / source["benchmark"]).rglob("*.json")):
        for r in json.loads(path.read_text())["records"]:
            text = r.get("origin_query") or r.get("prompt") or ""
            texts.setdefault(query_hash(text), text)
        if all(q in texts for q in table.index):
            break
    overlap = {"strict": len(set(table.index) & (strict | every_strict)),
               "loose": len({loose_hash(texts[q]) for q in table.index} & (loose | every_loose))}
    return table, texts, {"removed_for_leakage": int(leaked.query_hash.nunique()), "remaining_overlap_with_evidence": overlap}


def evaluate_scope(scope: str, snapshot: dict, used: dict, store: dict) -> dict:
    rng = random.Random(SEED)
    records = [r for r in snapshot["records"] if r["scope"] == scope]
    source = snapshot["selection"][scope]["chosen"]
    model_of = {r["provenance"]["dataset_model"]: r["model_id"] for r in records}
    models = candidates(model_of.values())
    table, texts, leakage = heldout(scope, source, model_of, used)
    queries = list(table.index)
    profiles = {q: understanding.analyze(texts[q][:50000]) for q in queries}
    dev = {r["model_id"]: r["value"] for r in records}
    price = {m.model_id: m.input_price_per_million + m.output_price_per_million for m in models}
    oracle = table.max(axis=1)
    out = {"source": source, "candidates": sorted(dev), "evidence_values": dev, "heldout_queries": len(queries), "leakage": leakage,
           "classifier_task_types": dict(Counter(p.task_type for p in profiles.values()).most_common())}
    passed, codes = Counter(), Counter()
    for q in queries:
        passing, excluded = filtering.filter_candidates(models, profiles[q], preferences.resolve(profiles[q]))
        passed[len(passing)] += 1
        codes.update(e.code for e in excluded)
    out["filter_stage"] = {"queries_by_number_of_candidates_passing": {str(k): v for k, v in sorted(passed.items())}, "exclusion_codes": dict(codes.most_common())}
    out["share_of_heldout_queries_where_this_evidence_applies"] = round(sum(p.task_type == scope for p in profiles.values()) / max(1, len(queries)), 4)

    def summary(picks: dict) -> dict:
        got = [float(table.at[q, picks[q]]) for q in queries if picks.get(q)]
        regret = [float(oracle[q] - table.at[q, picks[q]]) for q in queries if picks.get(q)]
        return {"answered": len(got), "mean_success": round(statistics.mean(got), 4) if got else None, "ci95": ci(got, rng),
                "mean_regret_to_per_query_oracle": round(statistics.mean(regret), 4) if regret else None,
                "most_chosen": dict(Counter(v for v in picks.values() if v).most_common(3))}

    best, cheapest, first = max(sorted(dev), key=dev.get), min(sorted(price), key=price.get), sorted(dev)[0]
    random_expected = [float(table.loc[q].mean()) for q in queries]
    out["baselines"] = {
        "R0_random_expected": {"mean_success": round(statistics.mean(random_expected), 4), "ci95": ci(random_expected, rng),
                               "mean_regret_to_per_query_oracle": round(statistics.mean(float(oracle[q]) for q in queries) - statistics.mean(random_expected), 4),
                               "note": "exact expectation of a uniform random choice"},
        "R1_strongest_on_evidence": {**summary({q: best for q in queries}), "note": "highest evidence value; uses the same information as ER-PCR"},
        "R2_cheapest_current_list_price": summary({q: cheapest for q in queries}),
        "R3_static_first_by_id": summary({q: first for q in queries}),
        "per_query_oracle": {"mean_success": round(float(oracle.mean()), 4), "note": "uses each held-out answer's own result; not achievable"},
        "best_single_model_in_hindsight": {"model": str(table.mean().idxmax()), "mean_success": round(float(table.mean().max()), 4)}}

    out["er_pcr"] = {}
    for name, weights in PROFILES.items():
        picks, statuses, margins, coverage, cells, rankable, tiers = {}, Counter(), [], [], 0, Counter(), Counter()
        costs = []
        for q in queries:
            rows, chosen, _ = decide(models, profiles[q], weights, store)
            picks[q] = chosen.selected_model_id
            statuses[chosen.decision_status] += 1
            if chosen.weight_margin is not None:
                margins.append(chosen.weight_margin)
            for row in rows:
                for dimension, e in row.evidence.items():
                    cells += 1
                    value = e if isinstance(e, dict) else e.model_dump()
                    if value.get("utility") is not None:
                        rankable[dimension] += 1
                    if dimension == "quality":
                        tiers[value.get("status")] += 1
            top = next((r for r in rows if r.model_id == chosen.selected_model_id), None)
            if top is not None:
                coverage.append(top.confidence)
                if top.estimated_cost_usd is not None:
                    costs.append(top.estimated_cost_usd)
        out["er_pcr"][name] = {**summary(picks), "decision_status": dict(statuses), "rankable_cells_by_objective": dict(rankable), "evidence_cells_total": cells,
                               "quality_evidence_status": dict(tiers), "mean_ranking_evidence_coverage_of_choice": round(statistics.mean(coverage), 4) if coverage else None,
                               "mean_current_list_price_estimate_usd": round(statistics.mean(costs), 6) if costs else None,
                               "weight_margin": {"defined_for": len(margins), "min": round(min(margins), 4) if margins else None,
                                                 "median": round(statistics.median(margins), 4) if margins else None},
                               "_picks": picks}
    in_scope = [q for q in queries if profiles[q].task_type == scope]
    out["on_queries_classified_as_scope"] = {"queries": len(in_scope)}
    if in_scope:
        for name in PROFILES:
            got = [float(table.at[q, m]) for q in in_scope if (m := out["er_pcr"][name]["_picks"][q])]
            out["on_queries_classified_as_scope"][name] = {"answered": len(got), "mean_success": round(statistics.mean(got), 4) if got else None, "ci95": ci(got, rng)}
        for label, model in (("R1_strongest_on_evidence", best), ("R2_cheapest_current_list_price", cheapest), ("R3_static_first_by_id", first)):
            got = [float(table.at[q, model]) for q in in_scope]
            out["on_queries_classified_as_scope"][label] = {"mean_success": round(statistics.mean(got), 4), "ci95": ci(got, rng)}
        out["on_queries_classified_as_scope"]["R0_random_expected"] = {"mean_success": round(float(table.loc[in_scope].mean(axis=1).mean()), 4)}

    out["ranking_agreement"] = {"evidence_vs_heldout_same_benchmark": kendall(dev, {m: float(table[m].mean()) for m in table.columns})}
    obs = splits.load(source["dataset"])
    loose_used = {h for v in used.values() for h in v["loose"]}
    for other in TRANSFER[scope]:
        rows = obs[(obs.benchmark == other) & obs.model.isin(model_of) & ~obs.loose_hash.isin(loose_used)]
        wide = rows.pivot_table(index="query_hash", columns="model", values="score").dropna(axis=1, thresh=1)
        wide = wide.dropna()
        if wide.empty:
            continue
        result = kendall(dev, {model_of[m]: float(wide[m].mean()) for m in wide.columns})
        out["ranking_agreement"][f"transfer_{other}"] = {**result, "queries": len(wide), "note": TRANSFER_NOTE[other]}

    # ---- properties on one representative in-scope request ----
    anchor = next((profiles[q] for q in in_scope), None) or understanding.analyze(BUILDER_REQUEST[scope])
    builder = understanding.analyze(BUILDER_REQUEST[scope])
    props: dict = {"request_task_type": anchor.task_type}
    base = {name: decide(models, anchor, w, store)[1] for name, w in PROFILES.items()}
    props["preference_responsiveness"] = {name: {"selected": s.selected_model_id, "status": s.decision_status, "weight_margin": s.weight_margin} for name, s in base.items()}
    props["same_evidence_while_fresh"] = {name: {"selected": decide(models, anchor, w, store, today=EARLIER)[1].selected_model_id} for name, w in PROFILES.items()}
    props["without_benchmark_evidence"] = {name: {"selected": (s := decide(models, anchor, w, {})[1]).selected_model_id, "status": s.decision_status} for name, w in PROFILES.items()}

    checks = []
    unconstrained = {name: decide(models, builder, w, store, filtered=True)[1] for name, w in PROFILES.items()}
    for label, constraint, satisfied in (
            ("exclude the usual choice", {"excluded_model_ids": [unconstrained["quality_first"].selected_model_id]}, lambda r: r.selected_model_id != unconstrained["quality_first"].selected_model_id),
            ("input price at most $0.50 per million", {"max_input_price_per_million": 0.5}, lambda r: r.selected_model_id is None or next(m for m in models if m.model_id == r.selected_model_id).input_price_per_million <= 0.5),
            ("response within 1 second (no latency evidence exists)", {"max_latency": 1.0}, lambda r: r.selected_model_id is None),
            ("strict privacy (no privacy evidence exists)", {"privacy_requirement": "strict"}, lambda r: r.selected_model_id is None)):
        for name, w in PROFILES.items():
            rows, chosen, excluded = decide(models, builder, w, store, filtered=True, **constraint)
            checks.append({"constraint": label, "profile": name, "selected": chosen.selected_model_id, "excluded": len(excluded), "satisfied": bool(satisfied(chosen))})
    props["hard_constraints"] = {"request": BUILDER_REQUEST[scope], "request_task_type": builder.task_type,
                                 "unconstrained_choice": {n: v.selected_model_id for n, v in unconstrained.items()}, "checks": len(checks), "satisfied": sum(c["satisfied"] for c in checks), "detail": checks}

    wide = splits.load(source["dataset"])
    wide = wide[(wide.config == source["config"]) & (wide.benchmark == source["benchmark"]) & wide.query_hash.isin(used[scope]["strict"]) & wide.model.isin(model_of)]
    matrix = wide.pivot_table(index="query_hash", columns="model", values="score").reindex(columns=sorted(model_of)).dropna().to_numpy()
    names = [model_of[m] for m in sorted(model_of)]
    noisy = {name: Counter() for name in PROFILES}
    for _ in range(BOOTSTRAP_RECORDS):
        sample = [rng.randrange(len(matrix)) for _ in range(len(matrix))]
        means = matrix[sample].mean(axis=0)
        resampled = {model: [EvidenceRecord(**{**next(r for r in store[model] if r.scope == scope).__dict__, "value": float(v)})] for model, v in zip(names, means)}
        for name, w in PROFILES.items():
            noisy[name][decide(models, anchor, w, resampled)[1].selected_model_id] += 1
    props["noisy_evidence"] = {"method": f"{BOOTSTRAP_RECORDS} bootstrap resamples of the evidence questions",
                               "same_choice_share": {n: round(noisy[n][base[n].selected_model_id] / BOOTSTRAP_RECORDS, 3) for n in PROFILES},
                               "choices": {n: dict(noisy[n].most_common(4)) for n in PROFILES}}
    missing: dict = {"leave_one_record_out_same_choice": {}, "random_drop_same_choice": {}}
    for name, w in PROFILES.items():
        same = sum(decide(models, anchor, w, {k: v for k, v in store.items() if k != model})[1].selected_model_id == base[name].selected_model_id for model in names)
        missing["leave_one_record_out_same_choice"][name] = f"{same}/{len(names)}"
        for fraction in (0.25, 0.5):
            hits = 0
            for _ in range(DROP_DRAWS):
                dropped = set(rng.sample(names, max(1, round(fraction * len(names)))))
                hits += decide(models, anchor, w, {k: v for k, v in store.items() if k not in dropped})[1].selected_model_id == base[name].selected_model_id
            missing["random_drop_same_choice"].setdefault(name, {})[str(fraction)] = round(hits / DROP_DRAWS, 3)
    props["missing_evidence"] = missing
    signature = lambda: [[(r.model_id, r.rank, r.robust_score, r.score_upper) for r in decide(models, anchor, w, store)[0]] for w in PROFILES.values()]
    props["deterministic"] = all(signature() == signature() for _ in range(20))
    timings = []
    for _ in range(300):
        started = time.perf_counter()
        decide(models, anchor, PROFILES["quality_and_cost"], store)
        timings.append((time.perf_counter() - started) * 1000)
    timings.sort()
    props["runtime_ms"] = {"candidates": len(models), "median": round(statistics.median(timings), 2), "p95": round(timings[int(0.95 * 299)], 2), "note": "this machine; filter, score and select"}
    out["properties"] = props

    rows, _, _ = decide(models, anchor, PROFILES["quality_and_cost"], store)
    frontier = [r.model_id for r in rows if not r.dominated_by]
    out["E8_pareto"] = {"frontier": sorted(frontier), "size": len(frontier), "candidates": len(rows),
                        "best_heldout_model_on_frontier": str(table.mean().idxmax()) in frontier, "note": "a set, not a choice; reported as a set"}
    for name in PROFILES:
        out["er_pcr"][name].pop("_picks")
    return out


def run() -> dict:
    snapshot = json.loads((benchmark_evidence.DATA / "evidence_snapshot.json").read_text())
    used = json.loads((GENERATED / "evidence_queries.json").read_text())
    store = benchmark_evidence.records()
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=OUT.parents[1]).stdout.strip()
    result = {"evaluated_as_of": str(TODAY), "code_commit": commit, "working_tree": "uncommitted changes present at the time of writing; see the report",
              "split_seed": SPLIT_SEED, "evaluation_seed": SEED, "dataset_revisions": snapshot["dataset_revisions"], "evidence_version": snapshot["version"],
              "python": platform.python_version(), "profiles": PROFILES,
              "not_run": {"E1": "the earlier scorer needs editorial ratings these candidates do not have", "E2-E5, E9": "need metadata or per-token features this evidence set does not add; not re-implemented here",
                          "E6": "needs calibration labels", "E7": "needs feedback; only simulated users exist", "E10a": "draft algorithm, superseded"},
              "scopes": {scope: evaluate_scope(scope, snapshot, used, store) for scope in sorted({r["scope"] for r in snapshot["records"]})}}
    OUT.mkdir(parents=True, exist_ok=True)
    EVALUATION.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, indent=1, default=str)
    (OUT / "evaluation.json").write_text(text)
    (EVALUATION / "evaluation.json").write_text(text)
    return result


if __name__ == "__main__":
    r = run()
    for scope, s in r["scopes"].items():
        print(f"\n=== {scope}: {s['source']['dataset']} {s['source']['benchmark']} | held-out {s['heldout_queries']} | leakage {s['leakage']}")
        print("filter stage:", s["filter_stage"])
        print("classifier:", s["classifier_task_types"], "| evidence applies to", s["share_of_heldout_queries_where_this_evidence_applies"])
        for k, v in s["baselines"].items():
            print(f"  {k:32} {v.get('mean_success')} {v.get('ci95', '')}")
        for k, v in s["er_pcr"].items():
            print(f"  ER-PCR {k:25} {v['mean_success']} {v['ci95']} status={v['decision_status']} chosen={v['most_chosen']}")
        print("  in-scope subset:", json.dumps(s["on_queries_classified_as_scope"]))
        print("  agreement:", json.dumps(s["ranking_agreement"]))
        p = s["properties"]
        print("  preference:", json.dumps(p["preference_responsiveness"]))
        print("  fresh:", p["same_evidence_while_fresh"], "\n  without evidence:", p["without_benchmark_evidence"])
        print("  constraints:", p["hard_constraints"]["satisfied"], "/", p["hard_constraints"]["checks"], "| noisy:", p["noisy_evidence"]["same_choice_share"])
        print("  missing:", json.dumps(p["missing_evidence"]), "\n  deterministic:", p["deterministic"], p["runtime_ms"], "| pareto", s["E8_pareto"])
