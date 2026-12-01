"""Read each downloaded dataset into one normalised table (processed/observations/<dataset>.parquet) and record what the raw files actually contain.

    python -m research.benchmarks.extract [dataset ...]

Raw files are never modified. Nothing is dropped silently: every removal is counted in processed/audit/<dataset>.cleaning.json.
"""
from __future__ import annotations

import json
import re
import sys
import tarfile

import numpy as np
import pandas as pd

from research.benchmarks import safe_pickle
from research.benchmarks.common import COLUMNS, loose_hash, query_hash
from research.benchmarks.manifest import PROCESSED, RAW


def _save(name, rows: pd.DataFrame, cleaning: dict, schema: dict) -> None:
    (PROCESSED / "observations").mkdir(parents=True, exist_ok=True)
    (PROCESSED / "audit").mkdir(parents=True, exist_ok=True)
    rows = rows.reindex(columns=COLUMNS)
    rows.to_parquet(PROCESSED / "observations" / f"{name}.parquet", index=False)
    (PROCESSED / "audit" / f"{name}.cleaning.json").write_text(json.dumps(cleaning, indent=2))
    (PROCESSED / "audit" / f"{name}.schema.json").write_text(json.dumps(schema, indent=2, default=str))
    print(f"{name}: {len(rows)} observations, {rows.query_hash.nunique()} unique queries, {rows.model.nunique()} models")


def _numeric(series, low=None, high=None):
    """Numbers, with anything non-finite or outside [low, high] marked missing. Returns (values, number invalidated)."""
    v = pd.to_numeric(series, errors="coerce").astype(float)
    bad = v.isin([np.inf, -np.inf])
    if low is not None:
        bad |= v < low
    if high is not None:
        bad |= v > high
    return v.mask(bad), int(bad.sum())


def routerbench():
    frames, cleaning, schema = [], {"invalid_values": {}, "removed_rows": {}}, {}
    for protocol in ("0shot", "5shot"):
        d = safe_pickle.load(RAW / "routerbench" / f"routerbench_{protocol}.pkl")
        models = [c for c in d.columns if "|" not in c and c not in ("sample_id", "prompt", "eval_name", "oracle_model_to_route_to")]
        schema[protocol] = {"rows": len(d), "columns": {c: str(t) for c, t in d.dtypes.items()}, "models": models, "benchmarks": int(d.eval_name.nunique())}
        dup = int(d.sample_id.duplicated().sum())
        cleaning["removed_rows"][f"{protocol}: repeated sample_id (first kept)"] = dup
        d = d.drop_duplicates("sample_id")
        q = d.prompt.map(query_hash); ql = d.prompt.map(loose_hash)
        for m in models:
            score, bad_s = _numeric(d[m], 0, 1)
            cost, bad_c = _numeric(d[f"{m}|total_cost"], 0, None)
            cleaning["invalid_values"][f"{protocol}:{m}"] = {"score": bad_s, "cost": bad_c}
            frames.append(pd.DataFrame({"dataset": "routerbench", "config": protocol, "benchmark": d.eval_name.values, "protocol": protocol,
                                        "official_split": [s.split(".")[-2] if s.count(".") >= 2 else None for s in d.sample_id], "query_hash": q.values, "loose_hash": ql.values,
                                        "model": m, "score": score.values, "cost_usd": cost.values,
                                        "empty_response": d[f"{m}|model_response"].fillna("").astype(str).str.strip().eq("").values}))
    schema["not_loaded"] = "routerbench_raw.pkl (1.2 GB) is checksummed but not deserialised: it holds the unprocessed generations behind the two processed files."
    _save("routerbench", pd.concat(frames, ignore_index=True), cleaning, schema)


def llmrouterbench():
    folder = PROCESSED / "llmrouterbench"
    if not (folder / "bench-release").exists():
        with tarfile.open(RAW / "llmrouterbench" / "bench-release.tar.gz") as t:
            unsafe = [m.name for m in t.getmembers() if m.name.startswith("/") or ".." in m.name.split("/") or m.issym() or m.islnk() or m.isdev()]
            if unsafe:
                raise SystemExit(f"archive has unsafe members: {unsafe[:3]}")
            t.extractall(folder, filter="data")
    rows, files, schema_keys, record_keys, mismatched = [], 0, set(), set(), 0
    for path in sorted((folder / "bench-release").rglob("*.json")):
        parts = path.relative_to(folder / "bench-release").parts
        benchmark, model_folder = parts[0], parts[-2]
        data = json.loads(path.read_text())
        files += 1
        schema_keys |= set(data)
        found = re.search(r"-(20\d{2})(\d{2})(\d{2})_(\d{6})\.json$", path.name)
        run_date = "-".join(found.groups()[:3]) if found else None
        mismatched += str(data.get("model_name")) != model_folder
        for r in data.get("records") or []:
            record_keys |= set(r)
            text = r.get("origin_query") or r.get("prompt") or ""
            rows.append((benchmark, str(data.get("split")), run_date, str(data.get("model_name") or model_folder), query_hash(text), loose_hash(text), r.get("score"),
                         r.get("prompt_tokens"), r.get("completion_tokens"), r.get("cost"),
                         not str(r.get("raw_output") or r.get("prediction") or "").strip()))
    d = pd.DataFrame(rows, columns=["benchmark", "official_split", "run_date", "model", "query_hash", "loose_hash", "score", "input_tokens", "output_tokens", "cost_usd", "empty_response"])
    cleaning = {"invalid_values": {}, "removed_rows": {}}
    for col, hi in (("score", 1), ("input_tokens", None), ("output_tokens", None), ("cost_usd", None)):
        d[col], cleaning["invalid_values"][col] = _numeric(d[col], 0, hi)
    cleaning["removed_rows"]["records with no query text"] = int((d.query_hash == query_hash("")).sum())
    d = d[d.query_hash != query_hash("")]
    before = len(d)
    d = d.sort_values(["run_date"], kind="stable").drop_duplicates(["benchmark", "model", "query_hash"], keep="last")
    cleaning["removed_rows"]["repeat of the same (benchmark, model, query) across runs or splits: latest run kept"] = before - len(d)
    cleaning["notes"] = {"files whose model_name differs from their folder": mismatched, "time_taken": "a whole-run duration; not copied, because it is not a per-request latency"}
    d["dataset"], d["config"], d["protocol"] = "llmrouterbench", "bench-release", None
    _save("llmrouterbench", d, cleaning, {"files": files, "top_level_keys": sorted(schema_keys), "record_keys": sorted(record_keys)})


def xroutebench():
    import pyarrow.parquet as pq
    frames, cleaning, schema = [], {"invalid_values": {}, "removed_rows": {}}, {}
    for path in sorted((RAW / "xroutebench").glob("*/*.parquet")):
        config, split = path.parent.name, path.stem
        d = pq.read_table(path).to_pandas()
        schema[f"{config}/{split}"] = {"rows": len(d), "columns": list(d.columns)}
        if config.endswith("_queries") or config == "llm_candidates" or "performance" not in d:
            continue
        out = pd.DataFrame({"dataset": "xroutebench", "config": config, "benchmark": d.task_name.astype(str), "official_split": split,
                            "empty_response": d.response.fillna("").astype(str).str.strip().eq("").values,
                            "query_hash": d["query"].map(query_hash), "loose_hash": d["query"].map(loose_hash), "model": d.model_name.astype(str)})
        for col, source, hi in (("score", "performance", 1), ("input_tokens", "input_tokens", None), ("output_tokens", "output_tokens", None), ("latency_s", "response_time", None)):
            values, bad = _numeric(d[source], 0, hi)
            out[col] = values.values
            cleaning["invalid_values"][f"{config}/{split}:{col}"] = bad
        before = len(out)
        out = out.drop_duplicates(["config", "benchmark", "model", "query_hash", "official_split"])
        cleaning["removed_rows"][f"{config}/{split}: repeated (benchmark, model, query)"] = before - len(out)
        frames.append(out)
    prices = pd.read_parquet(RAW / "xroutebench" / "llm_candidates" / "train.parquet")
    d = pd.concat(frames, ignore_index=True)
    p = prices.set_index("model_name")
    d["cost_usd"] = (d.input_tokens * pd.to_numeric(d.model.map(p.input_price_per_1m), errors="coerce") + d.output_tokens * pd.to_numeric(d.model.map(p.output_price_per_1m), errors="coerce")) / 1e6
    cleaning["notes"] = {"cost_usd": "derived with the dataset card's own formula from its candidate price table; historical, not current API pricing"}
    schema["llm_candidates_rows"] = prices.drop(columns=["description"]).to_dict("records")
    _save("xroutebench", d, cleaning, schema)


def personaroute():
    frames, cleaning, schema = [], {"invalid_values": {}, "removed_rows": {}}, {}
    base = RAW / "personaroute"
    for name in ("unified_qa_data", "llm_judge_results"):
        d = pd.read_csv(base / "raw" / f"{name}.csv")
        schema[name] = {"rows": len(d), "columns": list(d.columns)}
    for version in ("router_data", "router_data_v2"):
        d = pd.read_csv(base / "raw" / f"{version}.csv", usecols=lambda c: not c.endswith("embedding"))
        schema[version] = {"rows": len(d), "columns": list(d.columns)}
        before = len(d)
        d = d[d.llm.notna() & d["query"].notna()]
        cleaning["removed_rows"][f"{version}: rows without a model or query"] = before - len(d)
        score, bad = _numeric(d.effect, 0, 1)
        cleaning["invalid_values"][f"{version}:effect outside 0-1"] = bad
        cost, _ = _numeric(d.cost, 0, None)
        frames.append(pd.DataFrame({"dataset": "personaroute", "config": version, "benchmark": d.task_id.astype(str).values, "query_hash": d["query"].map(query_hash).values,
                                    "loose_hash": d["query"].map(loose_hash).values, "model": d.llm.astype(str).values, "score": score.values, "cost_usd": cost.values}))
    cleaning["notes"] = {"cost": "unit not stated, and the two versions differ by orders of magnitude; kept only for audit, never converted",
                         "effect": "a task metric (for example F1) that differs by task; user preference rows are simulated"}
    _save("personaroute", pd.concat(frames, ignore_index=True), cleaning, schema)


EXTRACTORS = {"routerbench": routerbench, "llmrouterbench": llmrouterbench, "xroutebench": xroutebench, "personaroute": personaroute}

if __name__ == "__main__":
    for chosen in sys.argv[1:] or list(EXTRACTORS):
        EXTRACTORS[chosen]()
