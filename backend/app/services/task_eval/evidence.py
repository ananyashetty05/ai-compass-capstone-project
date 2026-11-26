"""Completed task evaluations -> ER-PCR evidence, strictly scoped.

This uses the existing specification as written: an ``EvidenceRecord`` for the ``quality`` objective. No equation or weight changes, and therefore
quality still ranks ONLY when the user prioritised it (e.g. "the most accurate"); otherwise task fit alone ranks and ties remain ties.

A run is admissible only if it is completed, covers every case, has at least MIN_CASES_TO_RANK cases and measures a skill THIS request requires.
All candidates are compared on the same dataset hash. Runs are never matched by the broad task type, which would let (say) visual-counting accuracy
count as quality for ordinary questions. Error rates, chrF and listener scores are stored and shown but not converted into quality: that conversion
would be a new mapping needing its own justification.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from app.services.routing_engine.evidence import T2, T3, EvidenceRecord
from app.services.task_eval.runner import TASKS

MIN_CASES_TO_RANK = 30
# skill required by the request -> task whose accuracy measures it. First match wins, so one metric is used per request.
RANKING_TASKS = (("coding", "coding"), ("reasoning", "reasoning"), ("image_understanding", "image_qa"))


def admissible(run: Dict[str, Any]) -> bool:
    return run.get("status") == "completed" and run.get("n_scored") == run.get("n_cases") and (run.get("n_cases") or 0) >= MIN_CASES_TO_RANK


def records(candidates: Iterable[Any], required: List[str], task_type: str, runs_by_key: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[EvidenceRecord]]:
    task = next((t for skill, t in RANKING_TASKS if skill in required), None)
    if task is None:
        return {}
    metric = TASKS[task][1]
    latest: Dict[str, Dict[str, Any]] = {}
    pool = [(c, r) for c in candidates for r in runs_by_key.get((c.registry or {}).get("canonical_key"), []) if r.get("task") == task and admissible(r)]
    if not pool:
        return {}
    dataset = max(pool, key=lambda p: str(p[1]["started_at"]))[1]["dataset_sha256"]      # one dataset for everybody: the most recently evaluated one
    for c, r in pool:
        if r["dataset_sha256"] == dataset and (c.model_id not in latest or str(r["started_at"]) > str(latest[c.model_id]["started_at"])):
            latest[c.model_id] = r
    out: Dict[str, List[EvidenceRecord]] = {}
    for mid, r in latest.items():
        m = r["metrics"]
        value = m.get(metric)
        if not isinstance(value, (int, float)) or not 0 <= value <= 1:
            continue
        measured = r["executor"] != "imported_outputs"
        out[mid] = [EvidenceRecord(metric="quality", value=float(value), unit="0-1 share of test cases passed", source=f"AI Compass evaluation {r['dataset_id']} {r['dataset_version']}",
                                   tier=T3 if measured else T2, model_id=mid, date=str(r["started_at"])[:10], scope=task_type, sample_size=r["n_scored"],
                                   method=f"{metric}; dataset {r['dataset_sha256'][:12]}; executor {r['executor']}; endpoint {r['endpoint_model_id']}",
                                   rationale="Measured on the capability this request requires" if measured else "Scored from imported outputs produced outside AI Compass",
                                   uncertainty=(m.get("ci95_low"), m.get("ci95_high")) if m.get("ci95_low") is not None else None)]
    return out
