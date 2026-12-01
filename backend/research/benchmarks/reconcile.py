"""Match every dataset model to the catalogue using identifiers only, and record how each decision was reached.

    python -m research.benchmarks.reconcile

Evidence may attach only to `exact` and `verified_alias` matches, and only to that one offering id (ids carry the version). Display names never match
anything: a name-only resemblance is reported as `ambiguous` so a person can review it.
"""
from __future__ import annotations

import json
import re

import pandas as pd

from research.benchmarks.catalogue import GENERATED, SNAPSHOT
from research.benchmarks.manifest import DATASETS, PROCESSED, RAW

OUT = GENERATED / "reconciliation.json"
ATTACHABLE = {"exact", "verified_alias"}
NAMES_ARE_API_IDS = {"routerbench"}         # its columns are the providers' API ids (e.g. gpt-4-1106-preview); no other dataset's names are read this way
SERVING_SUFFIX = re.compile(r"(-(turbo|lite|fp8|fp4|bf16|awq|gptq))+$", re.I)


def official_ids(dataset: str) -> dict:
    """model name as the dataset writes it -> (official API model id or None, where that statement comes from, note)."""
    out = {}
    if dataset == "xroutebench":
        table = pd.read_parquet(RAW / "xroutebench" / "llm_candidates" / "train.parquet")
        for r in table.to_dict("records"):
            out[r["model_name"]] = (r["api_model_id"], "xRouteBench llm_candidates.api_model_id", f"served through {r['service']}")
    if dataset == "llmrouterbench":
        import yaml
        for path in sorted((RAW / "llmrouterbench" / "authors_code" / "config").glob("*.yaml")):
            for m in (yaml.safe_load(path.read_text()) or {}).get("models") or []:
                public = "openrouter.ai" in str(m.get("base_url"))
                note = None if public else "the authors' configuration points at a private or placeholder endpoint, so the served model id cannot be verified"
                out[str(m["name"])] = (str(m["api_model_name"]) if public else None, f"authors' configuration {path.name} @ {DATASETS[dataset]['code_files']['commit'][:12]}", note)
    return out


def _tail(model_id: str) -> str:
    return re.sub(r"[^a-z0-9]", "", model_id.split("/")[-1].lower())


def match(name: str, official, catalogue: list, name_is_api_id: bool = False) -> dict:
    ids = [(m, provider, oid) for m in catalogue for provider, oid in m["offerings"]]
    api_id, source, note = official or (None, None, None)
    # RouterBench writes provider API ids directly as model names ("gpt-4-1106-preview"); only a full-id equality counts for those.
    lookup, basis = (api_id, source) if api_id else (name if name_is_api_id else None, "the dataset's model string, which the dataset documents as the provider API id")
    exact = [x for x in ids if x[2] == lookup] if lookup else []
    folded = [x for x in ids if x[2].lower() == lookup.lower()] if lookup else []

    def result(status, why, rows=()):
        rows = list(rows)
        first = rows[0][0] if rows and status in ATTACHABLE else None
        return {"original_name": name, "official_api_id": api_id, "id_source": source, "status": status, "method": why, "canonical_key": first["key"] if first else None,
                "offering_id": rows[0][2] if first else None, "providers": sorted({x[1] for x in rows}) if first else [],
                "publication": first["publication"] if first else None, "routing_candidate": bool(first and first["routing_candidate"]),
                "candidates_not_attached": [] if first else sorted({x[2] for x in rows}), "note": note}

    for rows, status, how in ((exact, "exact", "complete provider id equal"), (folded, "verified_alias", "complete provider id equal ignoring letter case")):
        if rows:
            if len({x[0]["key"] for x in rows}) > 1:
                return result("ambiguous", f"{how}, but the id belongs to more than one catalogue model", rows)
            return result(status, f"{how}; id from {basis}", rows)
    if api_id:
        base = SERVING_SUFFIX.sub("", api_id)
        near = [x for x in ids if base != api_id and x[2].lower() == base.lower()]
        if near:
            return result("version_mismatch", "the benchmarked id is a differently served variant (turbo, lite or quantised) of a catalogue id", near)
    near = [x for x in ids if _tail(x[2]) == _tail(api_id or name)]
    if near:
        return result("ambiguous", "only the model-name part resembles a catalogue id; the provider id does not match", near)
    if api_id is None and note:
        return result("ambiguous", "no verifiable provider id is published for this model")
    return result("unmatched", "no catalogue offering has this id")


def reconcile() -> dict:
    catalogue = json.loads(SNAPSHOT.read_text())
    out = {"catalogue_snapshot": {k: catalogue[k] for k in ("taken_at", "source")}, "datasets": {}}
    for dataset in DATASETS:
        obs = pd.read_parquet(PROCESSED / "observations" / f"{dataset}.parquet", columns=["model", "benchmark"])
        official = official_ids(dataset)
        rows = []
        for name, group in obs.groupby("model"):
            found = match(name, official.get(name), catalogue["models"], name_is_api_id=dataset in NAMES_ARE_API_IDS)
            if dataset == "personaroute" and found["status"] in ATTACHABLE:
                raise SystemExit("PersonaRoute publishes display names only; a match here would be a name match")
            rows.append({**found, "dataset": dataset, "observations": int(len(group))})
        out["datasets"][dataset] = rows
    GENERATED.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    for dataset, rows in reconcile()["datasets"].items():
        counts = pd.Series([r["status"] for r in rows]).value_counts().to_dict()
        print(dataset, counts)
        for r in rows:
            if r["status"] in ATTACHABLE:
                print(f"    {r['status']:14} {r['original_name']} -> {r['offering_id']} [{r['publication']}{', routing candidate' if r['routing_candidate'] else ''}]")
