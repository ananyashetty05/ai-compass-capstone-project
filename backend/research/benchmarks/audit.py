"""Audit what was actually downloaded. Every number is computed from the files; the descriptions of each field are the dataset authors' where they give one.

    python -m research.benchmarks.audit

Writes research/results/benchmark_integration/audit.json and audit.md (the compatibility matrix included).
"""
from __future__ import annotations

import json
import re

import pandas as pd

from research.benchmarks import splits
from research.benchmarks.manifest import DATASETS, NOT_PURSUED, PROCESSED, RAW, UNAVAILABLE

from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "results" / "benchmark_integration"

# name -> (meaning, unit and scale, direction, how it was obtained, kind: measured | estimated | derived | labelled | simulated)
METRICS = {
    "routerbench": {
        "score": ("per-question success under the study's evaluator", "0-1 (not only 0 or 1)", "higher is better", "automatic evaluation of one generation", "measured"),
        "cost_usd": ("price of that generation when the study ran", "USD per question", "lower is better", "the study's total_cost column (price list and tokens of that time)", "derived")},
    "llmrouterbench": {
        "score": ("per-question success under each benchmark's own scorer", "0-1", "higher is better", "automatic for exact-answer and unit-test sets; model-judged for arenahard", "measured"),
        "input_tokens": ("prompt tokens reported for the call", "tokens", "not a quality measure", "reported by the serving API", "measured"),
        "output_tokens": ("completion tokens reported for the call", "tokens", "not a quality measure", "reported by the serving API", "measured"),
        "cost_usd": ("cost recorded for the call", "USD per question", "lower is better", "recorded by the authors' collector", "derived")},
    "xroutebench": {
        "score": ("the dataset's performance column", "0-1", "higher is better", "automatic scorer named in the metric column; see the scorer check below", "measured"),
        "input_tokens": ("prompt tokens", "tokens", "not a quality measure", "dataset column", "measured"),
        "output_tokens": ("completion tokens", "tokens", "not a quality measure", "dataset column", "measured"),
        "latency_s": ("response_time column", "seconds", "lower is better", "conditions (region, concurrency, streaming, retries) and date are not documented", "measured"),
        "cost_usd": ("tokens x the candidate table's per-million price", "USD per question", "lower is better", "derived here with the dataset card's formula", "derived")},
    "personaroute": {
        "score": ("the effect column: a different task metric per task", "0-1", "higher is better", "dataset column; user preference labels are simulated", "measured"),
        "cost_usd": ("cost column", "unit not stated; the two versions differ by orders of magnitude", "unknown", "dataset column", "estimated")},
}

# ER-PCR objective -> {dataset: (verdict, why)}. Verdicts: compatible | compatible_after_conversion | display_only | evaluation_only | not_available | not_compatible
MATRIX = {
    "task fit": {d: ("not_available", "No dataset documents which features a model or product offers. A benchmark score is not feature fit.") for d in DATASETS},
    "quality": {
        "llmrouterbench": ("compatible_after_conversion", "Mean per-question success over a fixed question set is a 0-1 score. Used only for coding (LiveCodeBench) and math (LiveMathBench), exact provider ids, at least 30 common questions, empty-answer limit."),
        "routerbench": ("evaluation_only", "Valid scores, but no model in it is identified with a catalogue model."),
        "xroutebench": ("display_only", "Disqualified as ranking evidence: see the scorer and empty-answer checks."),
        "personaroute": ("not_compatible", "A different metric per task, display names only, and no version identifiers.")},
    "cost": {
        "llmrouterbench": ("display_only", "What a call cost in 2025. ER-PCR's cost objective is the price of this request now."),
        "routerbench": ("evaluation_only", "2023-24 prices."),
        "xroutebench": ("display_only", "Derived from an undated price table of two particular hosts."),
        "personaroute": ("not_compatible", "No stated unit.")},
    "latency": {
        "llmrouterbench": ("not_available", "Only time_taken for a whole run, which is not a per-request latency."),
        "routerbench": ("not_available", "No timing."),
        "xroutebench": ("display_only", "Per-question seconds, but the measurement conditions and date are not documented, and the hosts are not the endpoints a user would call."),
        "personaroute": ("not_available", "No timing.")},
    "reliability": {d: ("not_available", "Success on benchmark questions is not service reliability. No dataset records request failures, uptime or retries.") for d in DATASETS},
    "risk / privacy": {d: ("not_available", "No data-handling, privacy or security information. Performance says nothing about risk.") for d in DATASETS},
}


def metric_stats(obs: pd.DataFrame, column: str) -> dict:
    values = pd.to_numeric(obs[column], errors="coerce")
    present = values.dropna()
    out = {"missing_rate": round(float(1 - len(present) / max(1, len(values))), 5), "observations": int(len(present))}
    if len(present):
        out.update(min=float(present.min()), median=float(present.median()), max=float(present.max()), distinct=int(present.nunique()),
                   share_exactly_0_or_1=round(float(present.isin([0, 1]).mean()), 4) if column == "score" else None)
    return out


def gsm8k_scorer_check() -> dict:
    """Reproducible evidence for the disqualification: answers scored wrong whose final boxed or last number IS the ground truth."""
    d = pd.read_parquet(RAW / "xroutebench" / "llmrouter_generic" / "train.parquet", columns=["task_name", "model_name", "response", "ground_truth", "performance"])
    d = d[d.task_name == "gsm8k"]

    def last_number(text):
        found = re.findall(r"-?\d[\d,]*(?:\.\d+)?", str(text).replace("{,}", ","))
        return found[-1].replace(",", "").rstrip(".") if found else None
    d = d.assign(expected=d.ground_truth.map(lambda s: str(s).split("####")[-1].strip().replace(",", "")), given=d.response.map(last_number),
                 right=pd.to_numeric(d.performance) == 1)
    out = {}
    for model, g in d.groupby("model_name"):
        wrong = g[~g.right]
        out[model] = {"questions": int(len(g)), "scored_wrong": int(len(wrong)), "scored_wrong_but_final_number_is_correct": int((wrong.given == wrong.expected).sum()),
                      "scored_right_with_correct_final_number": int((g[g.right].given == g[g.right].expected).sum())}
    return out


def audit() -> dict:
    result = {"datasets": {}, "unavailable": UNAVAILABLE, "not_pursued": NOT_PURSUED, "compatibility": MATRIX}
    all_obs = {}
    for name, spec in DATASETS.items():
        obs = splits.load(name)
        all_obs[name] = obs
        download = json.loads((RAW / name / "_download.json").read_text())
        key = ["config", "benchmark", "model", "query_hash", "official_split"]
        empties = {}
        if obs.empty_response.notna().any():
            g = obs.assign(e=obs.empty_response.astype(float)).groupby(["config", "benchmark", "model"]).e.mean()
            empties = {"model_benchmark_pairs_over_5_percent_empty": int((g > 0.05).sum()), "pairs": int(len(g)),
                       "worst": [{"config": c, "benchmark": b, "model": m, "empty_rate": round(float(v), 4)} for (c, b, m), v in g.sort_values(ascending=False).head(8).items()]}
        coverage = obs.groupby(["config", "benchmark"]).agg(models=("model", "nunique"), queries=("query_hash", "nunique"), observations=("model", "size"))
        result["datasets"][name] = {
            "identity": {k: spec[k] for k in ("repo", "paper", "authors", "year", "arxiv", "code", "data_license", "citation")} | {
                "revision": download["revision"], "downloaded": min(f["retrieved_at"] for f in download["files"].values())[:10], "excluded_files": download["excluded"]},
            "files": {k: {x: v[x] for x in ("size", "sha256", "verified_against", "url", "retrieved_at")} for k, v in download["files"].items()},
            "schema": json.loads((PROCESSED / "audit" / f"{name}.schema.json").read_text()),
            "cleaning": json.loads((PROCESSED / "audit" / f"{name}.cleaning.json").read_text()),
            "dimensions": {"observations": int(len(obs)), "unique_queries": int(obs.query_hash.nunique()), "models": int(obs.model.nunique()),
                           "benchmarks_or_tasks": int(obs.benchmark.nunique()), "downloaded_files": len(download["files"]),
                           "downloaded_bytes": sum(f["size"] for f in download["files"].values()), "model_names": sorted(obs.model.astype(str).unique())},
            "coverage": [{"config": c, "benchmark": b, **{k: int(v) for k, v in row.items()}} for (c, b), row in coverage.iterrows()],
            "metrics": {m: dict(zip(("meaning", "unit_scale", "direction", "collection", "kind"), text), **metric_stats(obs, m)) for m, text in METRICS[name].items()},
            "checks": {"duplicate_rows_after_cleaning": int(obs.duplicated(key).sum()),
                       "same_question_text_under_two_benchmarks": int((obs.groupby("query_hash").benchmark.nunique() > 1).sum()),
                       "dated_observations": int(obs.run_date.notna().sum()), "empty_answers": empties},
            "splits": json.loads((PROCESSED / "splits.json").read_text())["datasets"].get(name) if (PROCESSED / "splits.json").exists() else None}
    shared = {}
    names = list(all_obs)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared[f"{a} & {b}"] = len(set(all_obs[a].loose_hash) & set(all_obs[b].loose_hash))
    result["questions_shared_between_datasets"] = shared
    result["xroutebench_gsm8k_scorer_check"] = gsm8k_scorer_check()
    return result


def markdown(r: dict) -> str:
    lines = ["# Dataset audit", "", "Generated by `python -m research.benchmarks.audit` from the downloaded files. Do not edit by hand.", ""]
    for name, d in r["datasets"].items():
        i, n = d["identity"], d["dimensions"]
        lines += [f"## {name}", "", f"- **Paper:** {i['paper']} ({i['authors']}, {i['year']}, arXiv:{i['arxiv']})",
                  f"- **Source:** `{i['repo']}` at revision `{i['revision'][:12]}`, downloaded {i['downloaded']}", f"- **Data licence:** {i['data_license']}",
                  f"- **Citation:** {i['citation']}",
                  f"- **Size:** {n['downloaded_files']} files, {n['downloaded_bytes'] / 1e6:.1f} MB; {n['observations']:,} observations, {n['unique_queries']:,} unique questions, {n['models']} models, {n['benchmarks_or_tasks']} benchmarks or tasks"]
        if i["excluded_files"]:
            lines += ["- **Not downloaded:** " + "; ".join(f"{k}: {v}" for k, v in i["excluded_files"].items())]
        lines += ["", "| Metric | Meaning | Unit / scale | Direction | How obtained | Kind | Observations | Missing | Min / median / max |", "|---|---|---|---|---|---|---|---|---|"]
        for m, s in d["metrics"].items():
            spread = f"{s['min']:.4g} / {s['median']:.4g} / {s['max']:.4g}" if "min" in s else "-"
            lines.append(f"| {m} | {s['meaning']} | {s['unit_scale']} | {s['direction']} | {s['collection']} | {s['kind']} | {s['observations']:,} | {s['missing_rate']:.2%} | {spread} |")
        removed = {k: v for k, v in d["cleaning"]["removed_rows"].items() if v}
        invalid = {k: v for k, v in d["cleaning"]["invalid_values"].items() if (any(v.values()) if isinstance(v, dict) else v)}
        lines += ["", f"- **Rows removed:** {removed or 'none'}", f"- **Values set to missing as invalid:** {invalid or 'none'}",
                  f"- **Duplicate rows left:** {d['checks']['duplicate_rows_after_cleaning']}; **same question text under two benchmarks:** {d['checks']['same_question_text_under_two_benchmarks']}",
                  f"- **Observations with a run date:** {d['checks']['dated_observations']:,}"]
        if d["checks"]["empty_answers"]:
            e = d["checks"]["empty_answers"]
            lines.append(f"- **Empty answers:** {e['model_benchmark_pairs_over_5_percent_empty']} of {e['pairs']} model-benchmark pairs are over 5% empty. Worst: "
                         + "; ".join(f"{w['model']} on {w['benchmark']} {w['empty_rate']:.0%}" for w in e["worst"][:4]))
        if d["splits"]:
            lines.append(f"- **Split:** {d['splits']['rule']}; questions {d['splits']['queries']}")
        lines.append("")
    lines += ["## Questions shared between datasets (punctuation-insensitive match)", ""] + [f"- {k}: {v:,}" for k, v in r["questions_shared_between_datasets"].items()]
    lines += ["", "Datasets wrap the same question in different prompt templates, so this undercounts shared questions.", "",
              "## xRouteBench gsm8k scorer check", "", "| Model | Questions | Scored wrong | ...of which the final number is correct | Scored right with that same check |", "|---|---|---|---|---|"]
    for m, v in sorted(r["xroutebench_gsm8k_scorer_check"].items(), key=lambda kv: -kv[1]["scored_wrong_but_final_number_is_correct"]):
        lines.append(f"| {m} | {v['questions']} | {v['scored_wrong']} | {v['scored_wrong_but_final_number_is_correct']} | {v['scored_right_with_correct_final_number']} |")
    lines += ["", "The prompt asks only for a step-by-step answer; it requires no answer format.", "", "## Compatibility with ER-PCR's six objectives", "",
              "| Objective | " + " | ".join(DATASETS) + " |", "|---|" + "---|" * len(DATASETS)]
    for objective, row in r["compatibility"].items():
        lines.append(f"| {objective} | " + " | ".join(row[d][0].replace("_", " ") for d in DATASETS) + " |")
    lines.append("")
    for objective, row in r["compatibility"].items():
        reasons: dict = {}
        for d in DATASETS:
            reasons.setdefault(row[d][1], []).append(d)
        lines += [f"**{objective}.** " + " ".join(f"{'All datasets' if len(v) == len(DATASETS) else ', '.join(v)}: {k}" for k, v in reasons.items()), ""]
    lines += ["## Requested but not obtained", ""] + [f"- **{k}:** {v['paper']}. {v['reason']} (checked {v['checked']})" for k, v in r["unavailable"].items()]
    lines += [f"- **{k}:** {v}" for k, v in r["not_pursued"].items()]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    report = audit()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(report, indent=1, default=str))
    (OUT / "audit.md").write_text(markdown(report))
    print("audit written:", OUT)
