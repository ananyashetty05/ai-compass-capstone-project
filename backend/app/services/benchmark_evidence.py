"""Published research-benchmark results: (a) quality evidence for the existing ER-PCR evidence store, (b) historical facts for the Model Pool.

Both come from two files written by `research/benchmarks/build_evidence.py`; this module only reads and checks them. It adds no tier, anchor or rule:
a record it returns is an ordinary ``EvidenceRecord`` and ER-PCR's own freshness, tier, scope and conflict rules decide what happens to it.

Ranking evidence is OFF unless BENCHMARK_EVIDENCE_ENABLED. The Model Pool shows the results either way, as history.
"""
from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.logging import get_logger
from app.services.routing_engine.evidence import T2, EvidenceRecord, effective_tier, freshness
from app.services.routing_engine.policy import POLICY
from app.services.task_eval.evidence import MIN_CASES_TO_RANK

logger = get_logger(__name__)
DATA = Path(__file__).resolve().parents[1] / "data" / "benchmarks"
SCOPES = {"coding", "math"}
ATTACHABLE = {"exact", "verified_alias"}
FIELDS = ("metric", "value", "unit", "source", "tier", "model_id", "date", "scope", "method", "sample_size", "rationale", "kind", "url")


@lru_cache(maxsize=4)
def _read(path: str) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        logger.warning("benchmark data unavailable: %s", type(exc).__name__)
        return None


def problem(raw: Dict[str, Any]) -> Optional[str]:
    """Why a snapshot row may not become evidence. A file edited by hand cannot widen what the builder is allowed to produce."""
    v, n = raw.get("value"), raw.get("sample_size")
    if raw.get("metric") != "quality" or raw.get("tier") != T2:
        return "only documented (T2) quality records are allowed"
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not 0 <= v <= 1:
        return "value is not a number between 0 and 1"
    if raw.get("scope") not in SCOPES:
        return "task scope is not one this evidence supports"
    if not isinstance(n, int) or n < MIN_CASES_TO_RANK:
        return "too few cases"
    if not raw.get("model_id") or not raw.get("source") or (raw.get("provenance") or {}).get("identity") not in ATTACHABLE:
        return "identity or source is missing"
    return None


def records(path: Optional[Path] = None) -> Dict[str, List[EvidenceRecord]]:
    """model_id -> records. Invalid rows are left out; a repeated (model, metric, scope) is dropped entirely, never picked between."""
    snapshot = _read(str(path or DATA / "evidence_snapshot.json")) or {}
    seen: Dict[tuple, List[EvidenceRecord]] = {}
    for raw in snapshot.get("records") or []:
        why = problem(raw)
        if why:
            logger.warning("benchmark record rejected: %s", why)
            continue
        seen.setdefault((raw["model_id"], raw["metric"], raw["scope"]), []).append(EvidenceRecord(**{k: raw.get(k) for k in FIELDS}))
    out: Dict[str, List[EvidenceRecord]] = {}
    for key, found in sorted(seen.items()):
        if len(found) == 1:
            out.setdefault(key[0], []).append(found[0])
    return out


# ── Model Pool facts ────────────────────────────────────────────────────────────────────────────────────────────
STATUS = {"verified": "Verified", "partial": "Partially verified", "display": "Display only", "stale": "Stale", "unmatched": "Unmatched",
          "ineligible": "Not eligible"}


def evidence_status(identity: str, row: Dict[str, Any], routing_candidate: bool, today: Optional[date] = None) -> tuple:
    """(status code, plain-words explanation) for one benchmark result, decided with ER-PCR's own freshness rule."""
    if identity not in ATTACHABLE:
        return "unmatched", "This dataset model is not identified with a catalogue model, so nothing is attached to one."
    if not row.get("evidence"):
        return "display", "Shown only: " + (row.get("display_only_reason") or "it is not router evidence") + "."
    scope = row["evidence"]["scope"]
    if not routing_candidate:
        return "ineligible", f"Prepared as {scope} quality evidence, but this model is not a routing candidate, so no recommendation can use it."
    fresh = freshness(row.get("run_to"), POLICY.freshness_for("benchmark"), today)
    if fresh == "stale":
        tier = "an estimate" if effective_tier(T2, fresh) < T2 else "documented"
        return "stale", f"Used for {scope} quality when switched on, but older than {POLICY.freshness_for('benchmark')} days: ER-PCR counts it as {tier}."
    if fresh == "undated" or identity == "verified_alias":
        return "partial", f"Used for {scope} quality when switched on; " + ("the dataset gives no run date." if fresh == "undated" else "the id matched ignoring letter case.")
    return "verified", f"Used for {scope} quality when switched on."


def _results(dataset_id: str, dataset: Dict[str, Any], model: Dict[str, Any], routing_candidate: bool, today: Optional[date]) -> Dict[str, Any]:
    rows = []
    for row in model["rows"]:
        code, note = evidence_status(model["status"], row, routing_candidate, today)
        rows.append({**{k: v for k, v in row.items() if k != "display_only_reason"}, "status": code, "status_label": STATUS[code], "status_note": note})
    rows.sort(key=lambda r: (r["evidence"] is None, r["benchmark"], r["config"]))
    return {"dataset": dataset_id, "paper": dataset["paper"], "year": dataset["year"], "arxiv": dataset["arxiv"], "revision": dataset["revision"], "url": dataset["url"],
            "licence": dataset["licence"], "retrieved_at": dataset["retrieved_at"], "dataset_model": model["original_name"], "dataset_api_id": model["official_api_id"],
            "identity": model["status"], "identity_method": model["method"], "offering_id": model["offering_id"], "similar_ids_not_attached": model["candidates_not_attached"],
            "note": model["note"], "rows": rows}


def annotate(entries: List[Dict[str, Any]], path: Optional[Path] = None, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Adds ``dataset_results`` to catalogue entries that reconcile exactly, and one display-only discovery entry per dataset model that does not.
    No catalogue entry is added, merged or changed otherwise, and nothing becomes executable or routable."""
    pool = _read(str(path or DATA / "model_benchmarks.json"))
    for entry in entries:
        entry["dataset_results"] = []
    if not pool:
        return entries
    by_key = {e["key"]: e for e in entries if e["kind"] == "catalogue"}
    loose = []
    for dataset_id, dataset in sorted(pool["datasets"].items()):
        for model in dataset["models"]:
            if not model["rows"]:
                continue
            target = by_key.get(model["canonical_key"]) if model["status"] in ATTACHABLE else None
            if target is not None:
                target["dataset_results"].append(_results(dataset_id, dataset, model, bool(target.get("routing_candidate")), today))
                continue
            shown = _results(dataset_id, dataset, {**model, "status": "unmatched" if model["status"] in ATTACHABLE else model["status"]}, False, today)
            loose.append({
                "key": f"ds:{dataset_id}:{model['original_name']}", "kind": "dataset_listing", "name": model["original_name"], "developer": f"As named in {dataset_id}",
                "model_ids": [{"provider": dataset_id, "id": model["official_api_id"] or model["original_name"], "listed": False, "route_kind": "standard"}],
                "variants": [], "description": None, "sources": ["research_dataset"], "corroborated": False, "aa_match": None, "match_status": model["status"],
                "match_basis": model["method"], "verification": "Ambiguous match" if model["status"] == "ambiguous" else
                "Version mismatch" if model["status"] == "version_mismatch" else "Unmatched", "publication": "unmatched", "lifecycle": None, "availability": "unknown",
                "deprecated": False, "expires_at": None, "context_window": None, "max_output_tokens": None, "input_modalities": [], "output_modalities": [],
                "supported_parameters": [], "capabilities": [], "prices": [], "price_conflict": False, "benchmarks": [], "speeds": [], "adapter_supported": False,
                "executable": False, "execution_verified": False, "routing_candidate": False, "released_at": None, "released_at_kind": None, "run_cost": None,
                "routing_note": "A model named in a research dataset. It is not a catalogue model, cannot run here and is never recommended.",
                "updated_at": dataset["retrieved_at"], "dataset_results": [shown]})
    return entries + loose
