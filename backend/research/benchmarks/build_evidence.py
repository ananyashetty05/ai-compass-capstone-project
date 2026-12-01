"""Turn the EVIDENCE partition into (a) ER-PCR evidence records and (b) the Model Pool's benchmark facts. Deterministic: same inputs, same bytes.

    python -m research.benchmarks.build_evidence

What may become ranking evidence (declared here, applied by code; nothing is chosen by looking at which model wins):
  * metric: only QUALITY, and only from automatically checked success scores (unit tests, exact maths answers). Cost, latency, tokens, reliability, risk
    and task fit are never produced: dataset prices are historical, dataset timings have undocumented conditions, and a benchmark score is neither.
  * scope: only the two task types a benchmark family measures without stretching it: coding and math. Multiple-choice, open QA, judged and agentic
    benchmarks stay display-only, because ER-PCR's broad "reasoning" and "qa" types would apply them to unrelated requests.
  * identity: only `exact` / `verified_alias` reconciliations, keyed to that one offering id.
  * comparability: ONE source per scope, and the same queries for every model in it. Scores from different query sets are never mixed.
  * validity: a model's result on a benchmark is not evidence if more than MAX_EMPTY_RATE of its answers there are empty. An empty answer scored 0
    cannot be told apart from a failed collection or an answer the harness did not capture. (Added after the audit found this; the report shows what a
    different threshold would change.)
  * sample: at least MIN_CASES common queries (the rule ER-PCR's task evaluations already use).
  * trustworthy scorer: a source in DISPLAY_ONLY_SOURCES is never ranking evidence, with the audit finding that disqualified it. (Also added after the audit.)
  * source choice: most models that are routing candidates, then most matched models, then most common queries, then name order. The rule reads
    catalogue status and counts only, never a score.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from app.services.routing_engine.evidence import T2
from app.services.task_eval.evidence import MIN_CASES_TO_RANK as MIN_CASES
from research.benchmarks import splits
from research.benchmarks.catalogue import GENERATED
from research.benchmarks.manifest import DATASETS, RAW
from research.benchmarks.reconcile import ATTACHABLE, OUT as RECONCILIATION

APP_DATA = Path(__file__).resolve().parents[2] / "app" / "data" / "benchmarks"
VERSION = "benchmark_evidence_v1"
MAX_EMPTY_RATE = 0.05
SCOPES = {
    "coding": [("xroutebench", "llmrouter_generic", "mbpp"), ("xroutebench", "llmrouter_generic", "human_eval"), ("llmrouterbench", "bench-release", "livecodebench"),
               ("llmrouterbench", "bench-release", "humaneval"), ("llmrouterbench", "bench-release", "mbpp"), ("routerbench", "0shot", "mbpp")],
    "math": [("xroutebench", "llmrouter_generic", "math"), ("xroutebench", "llmrouter_generic", "gsm8k"), ("xroutebench", "llmrouter_generic", "aime_2020_2024"),
             ("llmrouterbench", "bench-release", "livemathbench"), ("llmrouterbench", "bench-release", "aime"), ("llmrouterbench", "bench-release", "math500"),
             ("llmrouterbench", "bench-release", "mathbench"), ("routerbench", "0shot", "grade-school-math")],
}
DISPLAY_ONLY_SOURCES = {
    "xroutebench": "Audit: the gsm8k scorer marks correct answers wrong although the prompt requires no answer format (answers boxed with words inside), unevenly "
                   "across models; some models have up to 95% empty answers on its maths sets and under 1% success on human_eval; generation settings are not documented."}
POOL_DATASETS = ("routerbench", "llmrouterbench", "xroutebench")          # PersonaRoute: display names and a different metric per task, so no pool figures
RELEASE_NOTE = "The dataset does not publish when each model was run."


def url(dataset: str) -> str:
    return f"https://huggingface.co/datasets/{DATASETS[dataset]['repo']}/tree/{DATASETS[dataset]['revision']}"


def family(benchmark: str) -> str:
    return "mmlu (all subjects)" if benchmark.startswith("mmlu-") else benchmark


def scope_of(dataset: str, config: str, benchmark: str):
    return next((s for s, options in SCOPES.items() if (dataset, config, benchmark) in options), None)


def common_scores(rows: pd.DataFrame, models: list) -> pd.DataFrame:
    """query x model scores, keeping only queries every listed model answered with a valid score."""
    table = rows[rows.model.isin(models)].pivot_table(index="query_hash", columns="model", values="score", aggfunc="mean")
    return table.reindex(columns=models).dropna()


def empty_rates(rows: pd.DataFrame) -> dict:
    return {m: float(g.empty_response.fillna(False).astype(bool).mean()) for m, g in rows.groupby("model")}


def options_for(scope: str, observations: dict, matched: dict, max_empty: float = MAX_EMPTY_RATE) -> list:
    found = []
    for dataset, config, benchmark in SCOPES[scope]:
        obs = observations[dataset]
        rows = obs[(obs.config == config) & (obs.benchmark == benchmark) & (obs.partition == "evidence")]
        identified = sorted(m for m in rows.model.unique() if m in matched[dataset])
        rates = empty_rates(rows)
        invalid = {m: round(rates[m], 4) for m in identified if rates[m] > max_empty}
        models = [m for m in identified if m not in invalid]
        table = common_scores(rows, models) if models else pd.DataFrame()
        found.append({"dataset": dataset, "config": config, "benchmark": benchmark, "matched_models": len(models),
                      "routing_candidates": sum(matched[dataset][m]["routing_candidate"] for m in models),"common_queries": len(table),
                      "excluded_empty_answers": invalid, "disqualified_source": DISPLAY_ONLY_SOURCES.get(dataset), "eligible": dataset not in DISPLAY_ONLY_SOURCES and bool(models) and len(table) >= MIN_CASES, "_table": table, "_rows": rows, "_models": models})
    return found


def choose(options: list):
    eligible = [o for o in options if o["eligible"]]
    if not eligible:
        return None
    return sorted(eligible, key=lambda o: (-o["routing_candidates"], -o["matched_models"], -o["common_queries"], o["dataset"], o["config"], o["benchmark"]))[0]


def records_from(chosen: dict, scope: str, matched: dict) -> list:
    dataset, benchmark, table = chosen["dataset"], chosen["benchmark"], chosen["_table"]
    spec, query_ids = DATASETS[dataset], splits.digest(table.index)
    out = []
    for model in chosen["_models"]:
        identity = matched[dataset][model]
        dates = chosen["_rows"][chosen["_rows"].model == model].run_date.dropna()
        out.append({
            "metric": "quality", "value": round(float(table[model].mean()), 6), "unit": "0-1 share of benchmark tasks solved (the dataset's own automatic score)",
            "source": f"{dataset} {benchmark} ({spec['repo']} @ {spec['revision']}, arXiv:{spec['arxiv']})", "tier": T2, "model_id": identity["offering_id"],
            "date": max(dates) if len(dates) else None, "scope": scope, "sample_size": int(len(table)), "kind": "benchmark", "url": url(dataset),
            "method": f"{VERSION}: mean score over the {len(table)} evidence-partition queries answered by all {len(chosen['_models'])} compared models",
            "rationale": f"Historical benchmark result for {benchmark} {('tasks' if scope == 'coding' else 'problems')}, not a measurement of this endpoint today. "
                         + ("" if len(dates) else RELEASE_NOTE + " ") + f"Benchmarked as '{model}' ({identity['note'] or 'authors’ listed provider id'}).",
            "provenance": {"dataset_model": model, "identity": identity["status"], "identity_method": identity["method"], "canonical_key": identity["canonical_key"],
                           "dataset_revision": spec["revision"], "queries_sha256": query_ids, "split": "official train" if dataset in splits.OFFICIAL else "seeded hash: evidence"}})
    return out


def why_not(dataset: str, benchmark: str, scope, identity: dict, empty, selection: dict) -> str:
    """Why this (model, benchmark) result is shown but is not router evidence. The first rule that applies."""
    if identity["status"] not in ATTACHABLE:
        return f"identity not established ({identity['status'].replace('_', ' ')})"
    if dataset in DISPLAY_ONLY_SOURCES:
        return "source disqualified. " + DISPLAY_ONLY_SOURCES[dataset]
    if scope is None:
        return "this benchmark is not mapped to an AI Compass task type that ranks quality (only coding and math are)"
    if empty is not None and empty > MAX_EMPTY_RATE:
        return f"{empty:.0%} of this model's answers here are empty (limit {MAX_EMPTY_RATE:.0%})"
    chosen = selection[scope]["chosen"]
    if chosen and (chosen["dataset"], chosen["benchmark"]) != (dataset, benchmark):
        return f"{chosen['dataset']} {chosen['benchmark']} is the one {scope} source, so that all models are compared on the same questions"
    return "not enough common questions for this source"


def pool_rows(dataset: str, obs: pd.DataFrame, rec_rows: list, records: list, selection: dict) -> list:
    """Per (dataset model, benchmark) aggregates over every query in the file, for display. Nothing here is read by ER-PCR."""
    if dataset == "routerbench":
        obs = obs[obs.config == "0shot"]
    obs = obs.assign(family=obs.benchmark.map(family))
    used = {(r["provenance"]["dataset_model"], r["scope"], r["source"].split()[1]): r for r in records if r["source"].startswith(dataset + " ")}
    out, identity = [], {r["original_name"]: r for r in rec_rows}
    grouped = obs.groupby(["model", "config", "family"], sort=True)
    for (model, config, bench), g in grouped:
        scored = g.score.dropna()
        scope = scope_of(dataset, config, bench)
        record = used.get((model, scope, bench))
        number = lambda s, f: None if s.dropna().empty else round(float(f(s.dropna())), 8)
        empty = number(g.empty_response.astype(float), pd.Series.mean) if "empty_response" in g and g.empty_response.notna().any() else None
        reason = None if record is not None else why_not(dataset, bench, scope, identity[model], empty, selection)
        out.append({"model": model, "config": config, "benchmark": bench, "task_scope": scope, "n": int(len(scored)), "score": number(scored, pd.Series.mean),
                    "input_tokens": number(g.input_tokens, pd.Series.median), "output_tokens": number(g.output_tokens, pd.Series.median),
                    "cost_usd": number(g.cost_usd, pd.Series.mean), "latency_s": number(g.latency_s, pd.Series.median),
                    "run_from": g.run_date.dropna().min() if g.run_date.notna().any() else None, "run_to": g.run_date.dropna().max() if g.run_date.notna().any() else None,
                    "empty_rate": empty, "display_only_reason": reason,
                    "evidence": None if record is None else {"value": record["value"], "sample_size": record["sample_size"], "scope": record["scope"]}})
    return out


def build() -> dict:
    reconciliation = json.loads(RECONCILIATION.read_text())
    observations = {d: splits.load(d) for d in POOL_DATASETS}
    matched = {d: {r["original_name"]: r for r in reconciliation["datasets"][d] if r["status"] in ATTACHABLE} for d in POOL_DATASETS}
    records, selection, queries = [], {}, {}
    for scope in SCOPES:
        options = options_for(scope, observations, matched)
        chosen = choose(options)
        sensitivity = {}
        for limit in (0.01, 0.05, 0.10, 1.0):
            alt = choose(options_for(scope, observations, matched, limit))
            sensitivity[str(limit)] = None if alt is None else {"source": f"{alt['dataset']}/{alt['benchmark']}", "models": [matched[alt['dataset']][m]["offering_id"] for m in alt["_models"]]}
        selection[scope] = {"max_empty_rate": MAX_EMPTY_RATE, "empty_rate_sensitivity": sensitivity, "chosen": None if chosen is None else {k: chosen[k] for k in ("dataset", "config", "benchmark")},
                            "options": [{k: v for k, v in o.items() if not k.startswith("_")} for o in options]}
        if chosen is None:
            continue
        records += records_from(chosen, scope, matched)
        used = chosen["_rows"][chosen["_rows"].query_hash.isin(chosen["_table"].index)]
        queries[scope] = {"strict": sorted(set(used.query_hash)), "loose": sorted(set(used.loose_hash))}
    keys = [(r["model_id"], r["metric"], r["scope"]) for r in records]
    if len(keys) != len(set(keys)):
        raise SystemExit("duplicate evidence for one (model, metric, scope)")
    downloads = {d: json.loads((RAW / d / "_download.json").read_text()) for d in POOL_DATASETS}
    stamps = [f["retrieved_at"] for d in downloads.values() for f in d["files"].values()]
    snapshot = {"version": VERSION, "dataset_revisions": {d: downloads[d]["revision"] for d in POOL_DATASETS}, "data_retrieved_at": max(stamps),
                "catalogue_snapshot": reconciliation["catalogue_snapshot"], "split": json.loads(json.dumps(splits.report())), "selection": selection, "records": records}
    pool = {"version": VERSION, "note": "Historical benchmark results. Not current prices, not live timings, and not read by the router.",
            "datasets": {d: {"revision": downloads[d]["revision"], "url": url(d), "paper": DATASETS[d]["paper"], "arxiv": DATASETS[d]["arxiv"], "year": DATASETS[d]["year"],
                             "licence": DATASETS[d]["data_license"], "retrieved_at": max(f["retrieved_at"] for f in downloads[d]["files"].values())[:10],
                             "models": [{**{k: r[k] for k in ("original_name", "official_api_id", "id_source", "status", "method", "canonical_key", "offering_id", "candidates_not_attached", "note")},
                                         "rows": []} for r in reconciliation["datasets"][d]]} for d in POOL_DATASETS}}
    for d in POOL_DATASETS:
        by_model = {m["original_name"]: m["rows"] for m in pool["datasets"][d]["models"]}
        for row in pool_rows(d, observations[d], reconciliation["datasets"][d], records, selection):
            by_model[row.pop("model")].append(row)
    APP_DATA.mkdir(parents=True, exist_ok=True)
    (APP_DATA / "evidence_snapshot.json").write_text(json.dumps(snapshot, indent=1, sort_keys=True))
    (APP_DATA / "model_benchmarks.json").write_text(json.dumps(pool, separators=(",", ":"), sort_keys=True))
    GENERATED.mkdir(exist_ok=True)
    (GENERATED / "evidence_queries.json").write_text(json.dumps(queries, separators=(",", ":"), sort_keys=True))
    return snapshot


if __name__ == "__main__":
    snapshot = build()
    for scope, s in snapshot["selection"].items():
        print(scope, "->", s["chosen"])
        for o in s["options"]:
            print(f"    {o['dataset']:14} {o['benchmark']:18} matched={o['matched_models']} routable={o['routing_candidates']} common={o['common_queries']} excluded={o['excluded_empty_answers']}")
        for t, v in s["empty_rate_sensitivity"].items():
            print("    threshold", t, v and (v["source"], len(v["models"])))
    for r in snapshot["records"]:
        print(f"  {r['scope']:6} {r['model_id']:45} quality={r['value']:.4f} n={r['sample_size']} date={r['date']}")
