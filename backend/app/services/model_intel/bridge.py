"""Registry -> ER-PCR bridge. DATA ONLY: it produces ``EvidenceRecord``s and capability sets; it changes no equation, weight or selection rule.

A benchmark becomes ranking evidence for the ``quality`` objective only when ALL hold (otherwise it is stored and displayable but never ranks):
  * its metric definition has a verified scale (scale_min < scale_max) - the value is rescaled to 0-1 with that scale, never guessed;
  * its definition names the task scopes it is valid for (``task_scopes``) - a general index is not per-task quality (see report: open decision);
  * the value lies inside the scale and the model maps to a catalogue model with at least one offering id.
Provenance is carried in ``source`` (name + URL + attribution) and ``rationale``; tier is T2 (documented by an identifiable third-party source).
Speed/price metrics are not bridged here: ER-PCR's latency/cost cells use per-request USD and end-to-end seconds, which AA's per-1M-token price and
TTFT/throughput are not; mapping them would be an algorithm extension and is documented, not enabled.
Gated by REGISTRY_EVIDENCE_BRIDGE_ENABLED (default off). Any failure falls back to the curated store unchanged.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from app.core.config import settings
from app.core.logging import get_logger
from app.services.routing_engine.evidence import T2, EvidenceRecord

logger = get_logger(__name__)
TTL_SECONDS = 600.0


def to_records(rows: Iterable[Dict[str, Any]], model_ids: Dict[str, List[str]]) -> Dict[str, List[EvidenceRecord]]:
    """rows: ``RegistryStore.current_benchmarks()``; model_ids: canonical_key -> offering model ids. Pure."""
    out: Dict[str, List[EvidenceRecord]] = {}
    for r in rows:
        lo, hi, v = r.get("scale_min"), r.get("scale_max"), r.get("value")
        scopes = [s for s in (r.get("task_scopes") or []) if s]
        if v is None or lo is None or hi is None or not scopes or not float(hi) > float(lo) or not float(lo) <= float(v) <= float(hi):
            continue
        if r.get("higher_is_better") is False:
            continue                                          # a lower-is-better metric is not a quality score; no inversion is invented here
        util = (float(v) - float(lo)) / (float(hi) - float(lo))
        date = r["retrieved_at"].date().isoformat() if r.get("retrieved_at") else None
        src = f"{r.get('name') or r['metric_key']} ({r['source_id']})" + (f" {r['url']}" if r.get("url") else "") + (f"; {r['attribution']}" if r.get("attribution") else "")
        for mid in model_ids.get(r["canonical_key"], []):
            for scope in scopes:
                out.setdefault(mid, []).append(EvidenceRecord(metric="quality", value=round(util, 6), unit="0-1 (rescaled from verified source scale)", source=src, tier=T2,
                                                              model_id=mid, date=date, scope=scope, method=f"{r['metric_key']} v{r.get('metric_version') or '-'}",
                                                              rationale="Registry benchmark; rescaled with the metric's verified scale; valid only for the stated task scope"))
    return out


_cache: Dict[str, Any] = {"at": 0.0, "store": None}
_lock = threading.Lock()


def reset_cache() -> None:
    with _lock:
        _cache.update(at=0.0, store=None)
        _caps_cache.update(at=0.0, map=None)


def merged_store(curated: Dict[str, List[EvidenceRecord]], store=None, now=time.monotonic) -> Dict[str, List[EvidenceRecord]]:
    """The curated store, plus registry records when the bridge is enabled. Never raises; never mutates ``curated``."""
    if not settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED:
        return curated
    with _lock:
        if _cache["store"] is not None and now() - _cache["at"] < TTL_SECONDS:
            extra = _cache["store"]
        else:
            extra = None
    if extra is None:
        try:
            from app.services.model_intel.store import RegistryStore
            s = store or RegistryStore()
            ids = {e.canonical_key: list(e.offering_ids) for e in s.catalog_index()}
            extra = to_records(s.current_benchmarks(), ids)
        except Exception as exc:                              # registry unavailable -> curated evidence only, honestly logged
            logger.warning("registry evidence bridge unavailable: %s", type(exc).__name__)
            return curated
        with _lock:
            _cache.update(at=now(), store=extra)
    if not extra:
        return curated
    merged = {k: list(v) for k, v in curated.items()}
    for k, v in extra.items():
        merged.setdefault(k, []).extend(v)
    return merged


# ── structured capability matching (no prompt->model mappings) ───────────────────────────────────────────────
def capability_status(required: Iterable[str], statuses: Dict[str, str]) -> Dict[str, str]:
    """required capability key -> supported | unsupported | unknown, from registry statuses. Absence of a record is 'unknown', never 'unsupported'."""
    return {c: statuses.get(c, "unknown") for c in required}


def registry_supported(canonical_keys_by_model: Dict[str, str], statuses_by_key: Dict[str, Dict[str, str]]) -> Dict[str, Set[str]]:
    """model_id -> capability keys the registry affirms (status 'supported' only). Used to ADD to a model's declared capabilities, never to remove."""
    return {mid: {c for c, st in statuses_by_key.get(ck, {}).items() if st == "supported"} for mid, ck in canonical_keys_by_model.items()}


_caps_cache: Dict[str, Any] = {"at": 0.0, "map": None}


def registry_capabilities(model_id: str, store=None, now=time.monotonic) -> Set[str]:
    """Capability keys the registry affirms for this model id (flag-gated; empty set otherwise or on any failure)."""
    if not settings.REGISTRY_INTELLIGENCE_ENABLED or not settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED:
        return set()
    with _lock:
        m = _caps_cache["map"] if (_caps_cache["map"] is not None and now() - _caps_cache["at"] < TTL_SECONDS) else None
    if m is None:
        try:
            from app.services.model_intel.store import RegistryStore
            s = store or RegistryStore()
            by_key = s.capabilities_by_model()
            m = {}
            for e in s.catalog_index():
                sup = {c for c, st in by_key.get(e.canonical_key, {}).items() if st == "supported"}
                for oid in e.offering_ids:
                    m.setdefault(oid, set()).update(sup)
        except Exception as exc:
            logger.warning("registry capabilities unavailable: %s", type(exc).__name__)
            return set()
        with _lock:
            _caps_cache.update(at=now(), map=m)
    return set(m.get(model_id, ()))
