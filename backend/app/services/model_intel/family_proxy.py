"""Task success and operational success for a current chat model that has none of its own, as a labelled ESTIMATE from its developer's measured models.

Process (tier T1, "estimate with a named process and rationale"; never a measurement, and never over a model's own record):
  task success per task type (coding, maths, reasoning): the MEDIAN Epoch AI score among that developer's other current chat models whose declared-benchmark
      result was evaluated inside the 180-day benchmark freshness window, when at least MIN_MODELS of them have one;
  operational success: the MEDIAN APIMODELS 30-day gateway success rate among that developer's matched models, on the same condition.
The median of recent results is used (amendment, 2026-12-02) because the earlier lowest-of-all rule, dated by the oldest result, made an estimate depend on how
many legacy models a developer still lists, which favoured developers with few evaluated models. The date of an estimate is the OLDEST contributing date. A model with its own record for that metric (and task type) keeps it; nothing is added over it.
ER-PCR's tiers, freshness and rival rules decide what these records can change; none of them is touched here.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Set

from app.services.model_intel import apimodels_snapshot, epoch
from app.services.model_intel.epoch import parse_date
from app.services.model_intel.snippet_metrics import FAMILY, NON_CHAT_NAME, NOT_CHAT, own_ids
from app.services.routing_engine.evidence import T1, EvidenceRecord

MIN_MODELS = 3
LIMIT = "An estimate by developer proxy, not a measurement of this model: the median figure of the developer's recently measured models is used."


def _chat(key: str) -> bool:
    slug, _, tail = key.partition(":")
    if NOT_CHAT.search(tail):
        return False
    return bool(re.match(FAMILY[slug], tail)) if slug in FAMILY else True


def is_chat(key: str, meta: Dict[str, Dict[str, Any]]) -> bool:
    m = meta.get(key) or {}
    out = m.get("out")
    if not out:
        return _chat(key)
    return "text" in out and (m.get("track") in (None, "text")) and not NON_CHAT_NAME.search(key)


def _median(values: List[float]) -> float:
    v = sorted(values)
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def records(observed: List[Dict[str, Any]], offerings_by_key: Dict[str, List[str]], current_keys: Optional[Set[str]], have: Dict[str, List[EvidenceRecord]],
            meta: Optional[Dict[str, Dict[str, Any]]] = None, today=None) -> Dict[str, List[EvidenceRecord]]:
    from app.services.model_intel.product_evidence import _fresh
    quality: Dict[tuple, List[tuple]] = {}
    for r, why in epoch.assess(observed):
        if why is None and r["canonical_key"] and _chat(r["canonical_key"]):
            o = r["observation"]
            if not _fresh(parse_date(o["evaluated_at"]).isoformat(), today):
                continue                     # only results inside the benchmark freshness window describe a developer's current models
            spec = epoch.BENCHMARKS[o["file"]]
            quality.setdefault((r["canonical_key"].split(":")[0], spec["scope"]), []).append((o["score"] * o["scale"], r["canonical_key"], parse_date(o["evaluated_at"]).isoformat(), spec))
    reliability: Dict[str, List[tuple]] = {}
    for r in observed:
        if r["source_id"] == apimodels_snapshot.SOURCE_ID and r["match_status"] == "matched" and r["canonical_key"] and r["observation"]["category"] == "language" and _chat(r["canonical_key"]):
            o = r["observation"]
            reliability.setdefault(r["canonical_key"].split(":")[0], []).append((o["success_percent"], r["canonical_key"], o["snapshot_date"]))
    meta = meta or {}
    pool_q: Dict[str, List[tuple]] = {}
    for (dev, scope), found in quality.items():
        pool_q.setdefault(scope, []).extend(found)
    pool_rel = [x for rows in reliability.values() for x in rows]
    from app.services.model_intel import snippet_metrics as SM
    devs = SM.by_developer()
    pool_if = _median([v["if"] for v in devs.values()])
    pool_safety = _median([v["safety"] for v in devs.values()])
    kind_rows: Dict[str, List[tuple]] = {}                              # APIMODELS categories for models that are not chat models
    for r in observed:
        if r["source_id"] == apimodels_snapshot.SOURCE_ID:
            kind_rows.setdefault(r["observation"]["category"], []).append((r["observation"]["success_percent"], r["observation"]["name"], r["observation"]["snapshot_date"]))
    def category_of(key: str, m: Dict[str, Any]) -> Optional[str]:
        out, track, name = m.get("out") or [], m.get("track"), key.lower()
        if track in ("image", "video", "audio") or "image" in name:
            return "image" if (track == "image" or "image" in name) else track
        if "transcribe" in name or "tts" in name or "whisper" in name or "lyria" in name or "jukebox" in name or "music" in name:
            return "audio"
        if track == "embedding" or "embeddings" in out or "embed" in name:
            return "embedding"
        return "language" if "translate" in name else None
    out: Dict[str, List[EvidenceRecord]] = {}
    for key, offerings in offerings_by_key.items():
        slug = key.partition(":")[0]
        if current_keys is not None and key not in current_keys:
            continue
        if not is_chat(key, meta):
            cat = category_of(key, meta.get(key) or {})
            rows_c = kind_rows.get(cat or "", [])
            if len(rows_c) >= 2:                                         # operational success only: the media and embedding categories have APIMODELS rows
                low = min(rows_c, key=lambda x: (x[0], x[1]))
                for model_id in own_ids(offerings):
                    if not any(r.metric == "reliability" for r in have.get(model_id, [])):
                        out.setdefault(model_id, []).append(EvidenceRecord(
                            metric="reliability", value=round(low[0] / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated by category proxy",
                            tier=T1, model_id=model_id, date=min(x[2] for x in rows_c), kind="telemetry", url=apimodels_snapshot.URL,
                            method=f"lowest of {len(rows_c)} {cat} models' published APIMODELS 30-day gateway success rates ({low[1]} {low[0]:g}%); reporting period unknown; sample size unknown",
                            rationale=f"An estimate by category proxy, not a measurement of this model. {apimodels_snapshot.LIMITS}"))
            continue
        for model_id in own_ids(offerings):
            mine = have.get(model_id, [])
            for scope in sorted({sc for _, sc in quality} | set(pool_q)):
                if any(r.metric == "quality" and r.scope == scope for r in mine):
                    continue
                dev_found = quality.get((slug, scope), [])
                if len(dev_found) >= MIN_MODELS:
                    found, label, pick, who = dev_found, f"median of {len(dev_found)} recent {slug} models", None, f"{slug} models"
                elif len(pool_q.get(scope, [])) >= MIN_MODELS:
                    found, label, pick, who = pool_q[scope], f"median of {len(pool_q[scope])} measured chat models (the developer has too few of its own)", None, "the pool of measured chat models"
                else:
                    continue
                if pick is None:
                    mid = _median([x[0] for x in found])
                    low = min(found, key=lambda x: abs(x[0] - mid)); low = (mid, low[1], low[2], low[3])
                else:
                    low = min(found, key=lambda x: (x[0], x[1]))
                spec = low[3]
                out.setdefault(model_id, []).append(EvidenceRecord(
                    metric="quality", value=round(low[0], 6), unit="0-1 benchmark success rate", source=f"{spec['name']} ({epoch.ATTRIBUTION}), estimated by developer proxy", tier=T1, model_id=model_id,
                    date=min(x[2] for x in found), scope=scope, kind="benchmark", url=spec["page"],
                    method=f"{label}: Epoch AI scores on {spec['name']} ({low[0]:.3f}); one chosen result per model",
                    rationale=f"{LIMIT.replace('the developer', who).replace('the lowest figure', 'the figure given by the stated rule')} {spec['covers']}."))
            rel = reliability.get(slug, [])
            if len(rel) < MIN_MODELS:
                rel = pool_rel
            if len(rel) >= MIN_MODELS and not any(r.metric == "reliability" for r in mine):
                mid = _median([x[0] for x in rel])
                low = min(rel, key=lambda x: (abs(x[0] - mid), x[1]))
                out.setdefault(model_id, []).append(EvidenceRecord(
                    metric="reliability", value=round(mid / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated by developer proxy",
                    tier=T1, model_id=model_id, date=min(x[2] for x in rel), kind="telemetry", url=apimodels_snapshot.URL,
                    method=f"median of {len(rel)} {slug if rel is not pool_rel else 'measured chat'} models' published APIMODELS 30-day gateway success rates (nearest model {low[1]} {low[0]:g}%); reporting period unknown; sample size unknown",
                    rationale=f"{LIMIT} {apimodels_snapshot.LIMITS}"))
    # instruction following and safety for chat models of developers that are not in the owner's table: the median of the table's developers, labelled
    for key, offerings in offerings_by_key.items():
        if (current_keys is not None and key not in current_keys) or not is_chat(key, meta):
            continue
        for model_id in own_ids(offerings):
            mine = have.get(model_id, []) + out.get(model_id, [])
            basis = f"the developer is not in the owner's table, so the median of its developers' figures is used (Safety Index {pool_safety:g}; IFBench {pool_if:g})"
            if not any(r.metric == "risk" for r in mine):
                out.setdefault(model_id, []).append(SM._proxy_safety(model_id, pool_safety, basis))
            if not any(r.metric == "quality" and r.source.startswith("IFBench") for r in mine):
                out.setdefault(model_id, []).extend(SM._proxy_if(model_id, pool_if, basis))
    return out
