"""Registry-backed candidate discovery: the Dynamic Model Intelligence Registry -> the candidate list ER-PCR filters, scores and selects from.

This module only decides WHO is a candidate. It changes no ER-PCR equation, weight, robustness rule or selection rule: candidates are ordinary
``ModelMetadata`` entries that go through the existing hard-constraint filtering and the existing (non-ecosystem) scoring path.

Rules
  * a candidate must have EVERY required capability at a VERIFIED level (provider documented / internally tested / capability-specific benchmark);
    third-party-reported, unknown and disputed never satisfy a requirement;
  * a required language must be provider documented (or internally tested) for THAT capability and direction;
  * credentials are never consulted (eligibility is separate from execution availability);
  * benchmarks and prices are attached as evidence with their metric identity; they do not become ranking inputs here;
  * if the registry is unavailable, not applicable to the request, or has no verified candidate, the caller falls back to the approved ecosystem and says so.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.core.logging import get_logger
from app.schemas.model import ModelMetadata
from app.services.model_intel import capability_registry as CR
from app.services.model_intel import languages as L
from app.services.routing_engine import registry_metrics
from app.services.routing_engine.types import CapabilityRequirement

logger = get_logger(__name__)
TTL_SECONDS = 300.0
FAILURE_TTL_SECONDS = 60.0

# Capability -> the routing tags that follow from it BY DEFINITION (the vocabulary the existing filtering and task-fit code already uses).
IMPLIED_CAPABILITY_TAGS = {"text-to-speech": ("audio-generation",)}
IMPLIED_TASK_TAGS = {"speech-to-text": ("audio",), "image_understanding": ("vision", "multimodal"), "text-to-speech": ("audio-generation",)}


@dataclass
class Snapshot:
    capabilities: Dict[str, Dict[str, Dict[str, Any]]]          # capability_registry.resolve()
    models: Dict[str, ModelMetadata]                            # canonical_key -> catalogue view (published only)
    benchmarks: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    version: Optional[int] = None
    evaluations: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    prices: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)      # current model-level reference prices


class RegistryDown(Exception):
    pass


_cache: Dict[str, Any] = {"at": -1e12, "snapshot": None, "error": None}
_lock = threading.Lock()


def enabled() -> bool:
    return str(settings.POOL_SOURCE).strip().lower() == "registry"


def reset_cache() -> None:
    with _lock:
        _cache.update(at=-1e12, snapshot=None, error=None)


def build_snapshot(store, models: List[ModelMetadata], version: Optional[int] = None) -> Snapshot:
    caps = CR.resolve(store.capability_rows(), store.language_rows())
    bench: Dict[str, List[Dict[str, Any]]] = {}
    for b in store.current_benchmarks():
        bench.setdefault(b["canonical_key"], []).append({
            "metric": b["metric_key"], "version": b.get("metric_version") or None, "name": b.get("name"), "value": b.get("value"), "unit": b.get("unit"),
            "scale_min": b.get("scale_min"), "scale_max": b.get("scale_max"), "task_scopes": list(b.get("task_scopes") or []), "source": b.get("source_id"),
            "retrieved_at": str(b.get("verified_at") or b.get("retrieved_at")), "url": b.get("url"), "attribution": b.get("attribution"),
            "used_in_ranking": False, "why_not_ranked": "no verified scale and task relevance for this metric"})
    evals: Dict[str, List[Dict[str, Any]]] = {}
    try:
        for r in getattr(store, "eval_runs", lambda: [])():
            evals.setdefault(r["canonical_key"], []).append(r)
    except Exception as exc:                                  # evaluations are optional evidence; their absence never disables the registry
        logger.warning("evaluation records unavailable: %s", type(exc).__name__)
    prices: Dict[str, List[Dict[str, Any]]] = {}
    try:
        for p in getattr(store, "current_prices", lambda: [])():          # one query for the whole snapshot, never one per model
            prices.setdefault(p["canonical_key"], []).append(dict(p))
    except Exception as exc:
        logger.warning("reference prices unavailable: %s", type(exc).__name__)
    return Snapshot(caps, {m.catalog["canonical_key"]: m for m in models if m.catalog}, bench, version, evals, prices)


def _load() -> Snapshot:
    from app.services.catalog import registry as catalog_registry
    from app.services.model_intel.store import RegistryStore
    if catalog_registry.origin() != "store":
        raise RegistryDown("the persisted catalogue is not available")
    snap = build_snapshot(RegistryStore(), catalog_registry.published_models(), catalog_registry.state().version)
    if not snap.capabilities:
        raise RegistryDown("the capability registry is empty")
    return snap


def snapshot(loader=None) -> Snapshot:
    """Cached registry view. Raises RegistryDown with a safe reason; failures are cached briefly so an outage does not slow every request."""
    if loader is not None:
        return loader()
    if not (settings.DATABASE_URL and settings.CATALOG_PERSISTENCE_ENABLED):
        raise RegistryDown("registry persistence is not configured")
    with _lock:
        age = time.monotonic() - _cache["at"]
        if _cache["snapshot"] is not None and age < TTL_SECONDS:
            return _cache["snapshot"]
        if _cache["error"] and age < FAILURE_TTL_SECONDS:
            raise RegistryDown(_cache["error"])
    try:
        snap = _load()
    except RegistryDown as exc:
        with _lock:
            _cache.update(at=time.monotonic(), snapshot=None, error=str(exc))
        raise
    except Exception as exc:                                        # missing tables, connection failure: report the class, never the DSN
        logger.warning("registry snapshot unavailable: %s", type(exc).__name__)
        reason = f"the registry could not be read ({type(exc).__name__})"
        with _lock:
            _cache.update(at=time.monotonic(), snapshot=None, error=reason)
        raise RegistryDown(reason) from None
    with _lock:
        _cache.update(at=time.monotonic(), snapshot=snap, error=None)
    return snap


def match_requirement(caps: Dict[str, Dict[str, Any]], req: CapabilityRequirement) -> Dict[str, Any]:
    """-> {eligible, unmet: [reason], matched: {capability: record}} for one model."""
    unmet: List[str] = []
    matched: Dict[str, Any] = {}
    for cap in req.capabilities:
        rec = caps.get(cap)
        if not rec or rec["status"] == "unknown":
            unmet.append(f"{cap}: unknown")
        elif rec["status"] != "supported":
            unmet.append(f"{cap}: {rec['status']}")
        elif rec["verification"] not in CR.VERIFIED:
            unmet.append(f"{cap}: only {rec['verification']}")
        else:
            matched[cap] = rec
    primary = req.capabilities[0] if req.capabilities else None
    if primary in matched:
        rec = matched[primary]
        for direction, wanted, modal, offered in (("input", req.input_languages, req.input_modalities, rec["input_modalities"]),
                                                  ("output", req.output_languages, req.output_modalities, rec["output_modalities"])):
            have = {L.primary(t) for t, v in rec["languages"][direction].items() if v["verification"] in CR.LANGUAGE_VERIFIED}
            for tag in wanted:
                if tag not in have:
                    unmet.append(f"{primary} {direction} language '{tag}': not documented")
            if not set(modal) <= set(offered):                       # an unrecorded modality is unknown, and unknown is never compliant
                unmet.append(f"{primary} {direction} modality {sorted(set(modal) - set(offered))}: not documented")
        pivot = rec.get("pivot_language")
        if pivot and req.input_languages and req.output_languages and pivot not in {*req.input_languages, *req.output_languages}:
            unmet.append(f"{primary} {'/'.join(req.input_languages)}->{'/'.join(req.output_languages)}: documented only to or from '{pivot}'")
    return {"eligible": not unmet and bool(matched), "unmet": unmet, "matched": matched}


# Tasks whose capability IS the thing asked for: a model verified for it is eligible whatever its integration route (the rule filtering already applies to
# image, video and audio generation). Text answering - with or without coding, reasoning, vision or video skills - is NOT such a task.
DEDICATED_TASKS = {"text-to-speech", "speech-to-text", "speech-translation", "translation", "embedding", "image-generation", "video-generation"}


def gate_basis(requirement: CapabilityRequirement, caps: Dict[str, Dict[str, Any]]) -> Optional[str]:
    """Why a developer-route candidate may answer an ordinary request. None = the existing audience gate decides, unchanged."""
    primary = requirement.capabilities[0] if requirement.capabilities else None
    if primary in DEDICATED_TASKS:
        return f"dedicated task: {primary}"
    general = caps.get("general-assistant")
    if general and general["status"] == "supported" and general["verification"] in CR.VERIFIED:
        return "documented general-purpose assistant"
    return None


def _candidate(view: ModelMetadata, caps: Dict[str, Dict[str, Any]], matched: Dict[str, Any], req: CapabilityRequirement, benchmarks: list, prices: Optional[list] = None) -> ModelMetadata:
    cat = view.catalog or {}
    verified = {c: r for c, r in caps.items() if r["status"] == "supported" and r["verification"] in CR.VERIFIED}
    offerings = [o for o in cat.get("offerings", []) if o.get("listed", True)]
    official = [o for o in offerings if o.get("authority") == "official_documentation"]
    endpoint = (official or [o for o in offerings if o["model_id"] == view.model_id and o["provider"] == view.provider] or offerings or [None])[0]
    primary_rec = matched[req.capabilities[0]]
    doc_url = next((e["url"] for e in primary_rec["evidence"] if e.get("url")), view.provider_source)
    m = view.model_copy(deep=True)
    if endpoint:
        m.model_id, m.provider = endpoint["model_id"], endpoint["provider"]
        m.input_price_per_million, m.output_price_per_million = endpoint.get("input_per_million"), endpoint.get("output_per_million")   # this endpoint's price only
        m.cost_per_1k_tokens = None if m.input_price_per_million is None else m.input_price_per_million / 1000
        # Name the provenance and verification date of THIS endpoint's price (they may differ from the catalogue view's primary offering).
        m.metric_provenance = {**(m.metric_provenance or {}), "pricing": "unavailable" if m.input_price_per_million is None else
                               ("provider_published" if endpoint.get("authority") in ("official_documentation", "developer_repository") else "aggregator_reported")}
        m.metric_dates = {k: v for k, v in {**(m.metric_dates or {}), "pricing": endpoint.get("price_verified_at")}.items() if v}
    tags = set(verified)
    for c in verified:
        tags |= set(IMPLIED_CAPABILITY_TAGS.get(c, ()))
    m.capabilities = sorted(tags)
    tasks = set(m.supported_tasks or []) | tags
    for c in verified:
        tasks |= set(IMPLIED_TASK_TAGS.get(c, ()))
    m.supported_tasks = sorted(tasks)
    m.modalities = sorted(set(m.modalities or []) | {x for r in verified.values() for x in r["input_modalities"] + r["output_modalities"]})
    m.provider_source = doc_url
    m.external_url = doc_url or m.external_url
    m.metric_provenance = {**(m.metric_provenance or {}), "capabilities": "provider_published"}
    from app.services.catalog.registry import ADAPTER_PROVIDERS            # adapter support follows the chosen endpoint's provider
    m.adapter_compatible = m.provider.lower() in ADAPTER_PROVIDERS
    m.registry = {
        "canonical_key": cat.get("canonical_key"), "model_variant": m.model_name, "provider": m.provider, "endpoint_model_id": m.model_id,
        "endpoint_authority": (endpoint or {}).get("authority"), "specialised": req.specialised, "gate_basis": gate_basis(req, caps),
        "pivot_language": matched[req.capabilities[0]].get("pivot_language"),
        "matched_capabilities": {c: {"verification": r["verification"], "sources": r["sources"], "evidence": r["evidence"],
                                     "input_modalities": r["input_modalities"], "output_modalities": r["output_modalities"],
                                     "languages": {d: {t: v for t, v in r["languages"][d].items() if L.primary(t) in set(getattr(req, f"{d}_languages"))} for d in ("input", "output")}}
                                 for c, r in matched.items()},
        "benchmarks": benchmarks,
        "prices": list(prices or []),
        "references": registry_metrics.references(benchmarks) + registry_metrics.reference_price_references(list(prices or [])) + ([] if m.input_price_per_million is not None else
                                                                 registry_metrics.route_price_references(offerings, m.model_id, m.provider)),
    }
    return m


def _latest_per_task(runs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in runs:
        if r["task"] not in out or str(r["started_at"]) > str(out[r["task"]]["started_at"]):
            out[r["task"]] = r
    return [out[k] for k in sorted(out)]


def ranking_basis(rows, evidence_attached: int, bridge_enabled: bool) -> Dict[str, Any]:
    """Why this ranking came out as it did, from the scored rows themselves."""
    objectives = sorted(rows[0].score_weights) if rows else []
    scores = sorted({r.robust_score for r in rows})
    fit = sorted({r.utilities.get("preference_alignment") for r in rows}, key=lambda v: -1.0 if v is None else v)
    why = []
    if len(rows) > 1 and len(scores) == 1:
        if objectives == ["preference_alignment"]:
            why.append("Only task fit ranked in this request.")
        if len(fit) > 1:
            why.append("Task fit differs between candidates but the weighted scores are equal.")
        elif fit[0] == 0:
            why.append("Task fit is 0 for every candidate: none declares the tag the task-fit measure looks for in this kind of request.")
        else:
            why.append(f"Task fit is {fit[0]} for every candidate: they declare the same tags relevant to the detected task.")
        if "quality" not in objectives:
            why.append("Task-specific quality measurements would rank only if you ask for accuracy or prioritise quality.")
        elif not evidence_attached:
            why.append("Quality was prioritised but no admissible task-specific measurement exists for these candidates.")
    return {"ranking_objectives": objectives, "distinct_scores": len(scores), "task_fit_values": fit, "tied": len(rows) > 1 and len(scores) == 1, "why": why,
            "task_evaluation_records_used": evidence_attached, "evidence_bridge_enabled": bridge_enabled}


@dataclass
class Discovery:
    requirement: CapabilityRequirement
    candidates: List[ModelMetadata] = field(default_factory=list)
    fallback_reason: Optional[str] = None
    registry_models: int = 0
    unmet_summary: Dict[str, int] = field(default_factory=dict)
    version: Optional[int] = None
    evaluations: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return bool(self.candidates) and self.fallback_reason is None

    def report(self, used: bool) -> Dict[str, Any]:
        return {"used": used, "requirement": self.requirement.model_dump(), "registry_models_with_capability_records": self.registry_models,
                "verified_candidates": len(self.candidates), "fallback_reason": None if used else self.fallback_reason,
                "unmet_reasons": dict(sorted(self.unmet_summary.items(), key=lambda kv: -kv[1])[:8]), "catalogue_version": self.version,
                "candidates": {c.model_id: c.registry for c in self.candidates} if used else {}}


def discover(requirement: CapabilityRequirement, loader=None) -> Discovery:
    d = Discovery(requirement)
    if not requirement.applicable:
        d.fallback_reason = requirement.reason
        return d
    try:
        snap = snapshot(loader)
    except RegistryDown as exc:
        d.fallback_reason = f"Registry unavailable: {exc}."
        return d
    d.registry_models, d.version, d.evaluations = len(snap.capabilities), snap.version, snap.evaluations
    disabled = {p.strip().lower() for p in settings.DISABLED_PROVIDERS.split(",") if p.strip()}
    seen: set = set()
    for key in sorted(snap.capabilities):
        view = snap.models.get(key)
        if view is None:
            continue                                                # not published in the catalogue (retired or unverified)
        res = match_requirement(snap.capabilities[key], requirement)
        if not res["eligible"]:
            for u in res["unmet"]:
                d.unmet_summary[u] = d.unmet_summary.get(u, 0) + 1
            continue
        cand = _candidate(view, snap.capabilities[key], res["matched"], requirement, snap.benchmarks.get(key, []), snap.prices.get(key, []))
        cand.registry["evaluations"] = [{k: (str(r[k]) if k == "started_at" else r.get(k)) for k in ("task", "status", "reason", "metrics", "n_cases", "n_scored", "dataset_id", "dataset_version", "executor", "endpoint_model_id", "started_at")}
                                        for r in _latest_per_task(snap.evaluations.get(key, []))]
        if cand.provider.lower() in disabled or (cand.model_id, cand.provider) in seen:
            continue
        seen.add((cand.model_id, cand.provider))
        d.candidates.append(cand)
    # Order only breaks exact ties in ER-PCR (its documented last tie-break): neutral and reproducible, alphabetical by model variant.
    d.candidates.sort(key=lambda c: (c.model_name.lower(), c.model_id))
    ids = [c.model_id for c in d.candidates]
    for i, c in enumerate(d.candidates, 1):
        if ids.count(c.model_id) > 1:
            c.model_id = f"{c.provider.lower()}/{c.model_id}"
        c.fallback_priority = i
    if not d.candidates:
        d.fallback_reason = "No registry model variant has verified evidence for every required capability" + (" and language." if requirement.input_languages or requirement.output_languages else ".")
    return d
