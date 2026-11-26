"""Persist an evaluation run, and publish its metric as a benchmark record only when the run is complete."""
from __future__ import annotations

from typing import Any, Dict

from app.services.model_intel import normalize as N
from app.services.task_eval.runner import TASKS

SOURCE_ID = "ai_compass_evaluation"
# metric -> (name, unit, scale_min, scale_max, higher_is_better)
METRICS = {
    "aic_reasoning_accuracy": ("Reasoning accuracy", "share of cases", 0.0, 1.0, True),
    "aic_coding_pass_rate": ("Coding test pass rate", "share of cases", 0.0, 1.0, True),
    "aic_image_qa_accuracy": ("Visual counting accuracy", "share of cases", 0.0, 1.0, True),
    "aic_translation_chrf": ("Translation chrF2", "chrF 0-100", 0.0, 100.0, True),
    "aic_asr_wer": ("Word error rate", "errors per reference word", None, None, False),
    "aic_tts_mos": ("Listener mean opinion score", "1-5", 1.0, 5.0, True),
}


def record(store, run: Dict[str, Any]) -> bool:
    stored = store.save_eval_run(run)
    if not stored or run["status"] != "completed":
        return stored
    metric = TASKS[run["task"]][1]
    name, unit, lo, hi, higher = METRICS[metric]
    version = f"{run['dataset_version']}:{run['dataset_sha256'][:12]}"
    kind = "manual" if run["executor"] == "imported_outputs" else "telemetry"
    evidence_id = store.add_evidence(source_id=SOURCE_ID, source_kind=kind, url=None, content_hash=run["dataset_sha256"],
                                     note=f"run {run['run_id']}; {run['n_scored']}/{run['n_cases']} cases; executor {run['executor']}; endpoint {run['endpoint_model_id']}")
    # task_scopes stays EMPTY on purpose: the generic evidence bridge must never apply these to a whole task type (see task_eval/evidence.py).
    definition = N.MetricDef(metric, version, name, unit=unit, scale_min=lo, scale_max=hi, higher_is_better=higher, task_scopes=(), source_id=SOURCE_ID,
                             description=f"AI Compass dataset {run['dataset_id']} {run['dataset_version']}")
    store.add_benchmark(run["canonical_key"], definition, run["metrics"][metric], SOURCE_ID, evidence_id)
    return stored
