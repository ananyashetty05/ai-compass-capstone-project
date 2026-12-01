"""Task success and operational success for a current chat model that has none of its own, as a labelled ESTIMATE from its developer's measured models.

Process (tier T1, "estimate with a named process and rationale"; never a measurement, and never over a model's own record):
  task success per task type (coding, maths, reasoning): the LOWEST Epoch AI score among that developer's other current chat models that have the declared
      benchmark's single chosen result, when at least MIN_MODELS of them do;
  operational success: the LOWEST APIMODELS 30-day gateway success rate among that developer's matched models, on the same condition.
The lowest figure is used so that a model is never credited with more than its developer's weakest measured model. The date of an estimate is the OLDEST
contributing date, so it goes stale when any part would. A model with its own record for that metric (and task type) keeps it; nothing is added over it.
ER-PCR's tiers, freshness and rival rules decide what these records can change; none of them is touched here.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Set

from app.services.model_intel import apimodels_snapshot, epoch
from app.services.model_intel.epoch import parse_date
from app.services.model_intel.snippet_metrics import FAMILY, NOT_CHAT
from app.services.routing_engine.evidence import T1, EvidenceRecord

MIN_MODELS = 3
LIMIT = "An estimate by developer proxy, not a measurement of this model: the lowest figure among the developer's measured models is used."


def _chat(key: str) -> bool:
    slug, _, tail = key.partition(":")
    if NOT_CHAT.search(tail):
        return False
    return bool(re.match(FAMILY[slug], tail)) if slug in FAMILY else True


def records(observed: List[Dict[str, Any]], offerings_by_key: Dict[str, List[str]], current_keys: Optional[Set[str]], have: Dict[str, List[EvidenceRecord]]) -> Dict[str, List[EvidenceRecord]]:
    quality: Dict[tuple, List[tuple]] = {}
    for r, why in epoch.assess(observed):
        if why is None and r["canonical_key"] and _chat(r["canonical_key"]):
            o = r["observation"]
            spec = epoch.BENCHMARKS[o["file"]]
            quality.setdefault((r["canonical_key"].split(":")[0], spec["scope"]), []).append((o["score"] * o["scale"], r["canonical_key"], parse_date(o["evaluated_at"]).isoformat(), spec))
    reliability: Dict[str, List[tuple]] = {}
    for r in observed:
        if r["source_id"] == apimodels_snapshot.SOURCE_ID and r["match_status"] == "matched" and r["canonical_key"] and r["observation"]["category"] == "language" and _chat(r["canonical_key"]):
            o = r["observation"]
            reliability.setdefault(r["canonical_key"].split(":")[0], []).append((o["success_percent"], r["canonical_key"], o["snapshot_date"]))
    out: Dict[str, List[EvidenceRecord]] = {}
    for key, offerings in offerings_by_key.items():
        slug = key.partition(":")[0]
        if (current_keys is not None and key not in current_keys) or not _chat(key):
            continue
        for model_id in sorted({o for o in offerings if ":" not in o and o.count("/") <= 1}):
            mine = have.get(model_id, [])
            for (dev, scope), found in quality.items():
                if dev != slug or len(found) < MIN_MODELS or any(r.metric == "quality" and r.scope == scope for r in mine):
                    continue
                low = min(found, key=lambda x: (x[0], x[1]))
                spec = low[3]
                out.setdefault(model_id, []).append(EvidenceRecord(
                    metric="quality", value=round(low[0], 6), unit="0-1 benchmark success rate", source=f"{spec['name']} ({epoch.ATTRIBUTION}), estimated by developer proxy", tier=T1, model_id=model_id,
                    date=min(x[2] for x in found), scope=scope, kind="benchmark", url=spec["page"],
                    method=f"lowest of {len(found)} {slug} models' Epoch AI scores on {spec['name']} ({low[1]} {low[0]:.3f}); one chosen result per model",
                    rationale=f"{LIMIT} {spec['covers']}."))
            rel = reliability.get(slug, [])
            if len(rel) >= MIN_MODELS and not any(r.metric == "reliability" for r in mine):
                low = min(rel, key=lambda x: (x[0], x[1]))
                out.setdefault(model_id, []).append(EvidenceRecord(
                    metric="reliability", value=round(low[0] / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated by developer proxy",
                    tier=T1, model_id=model_id, date=min(x[2] for x in rel), kind="telemetry", url=apimodels_snapshot.URL,
                    method=f"lowest of {len(rel)} {slug} models' published APIMODELS 30-day gateway success rates ({low[1]} {low[0]:g}%); reporting period unknown; sample size unknown",
                    rationale=f"{LIMIT} {apimodels_snapshot.LIMITS}"))
    return out
