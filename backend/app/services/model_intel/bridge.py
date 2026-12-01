"""Registry -> ER-PCR bridge. DATA ONLY: it produces ``EvidenceRecord``s and capability sets; it changes no equation, weight or selection rule.

A benchmark becomes ranking evidence for the ``quality`` objective only when ALL hold (otherwise it is stored and displayable but never ranks):
  * its metric definition has a verified scale (scale_min < scale_max) - the value is rescaled to 0-1 with that scale, never guessed;
  * its definition names the task scopes it is valid for (``task_scopes``) - a general index is not per-task quality (see report: open decision);
  * the value lies inside the scale and the model maps to a catalogue model with at least one offering id.
A per-request COST record is created only from token counts MEASURED on at least ``observed.MIN_SAMPLES`` successful requests to that model, priced with a
reference price when the endpoint publishes none. A price per million tokens is never passed to the scorer, and no token count is invented. Latency is never
derived from time-to-first-token or output speed, and Artificial Analysis's standard-request time (computed from those two) is display only; only measured
end-to-end telemetry (already read by the scorer) or a curated evidence record supplies latency.

Provenance is carried in ``source`` (name + URL + attribution) and ``rationale``; tier is T2 (documented by an identifiable third-party source).
Gated by REGISTRY_EVIDENCE_BRIDGE_ENABLED (default off). Any failure falls back to the curated store unchanged.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from app.core.config import settings
from app.core.logging import get_logger
from app.services.model_intel import apimodels, apimodels_snapshot, epoch, family_proxy, product_evidence, snippet_metrics
from app.services.routing_engine.evidence import T1, T2, EvidenceRecord
from app.services.routing_engine.observed import MIN_SAMPLES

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


def _with_published(curated: Dict[str, List[EvidenceRecord]], live: Dict[str, List[EvidenceRecord]]) -> Dict[str, List[EvidenceRecord]]:
    """Adds the stored research-benchmark records, except for a task type the registry already covers: scores from two benchmarks are never compared."""
    if not settings.BENCHMARK_EVIDENCE_ENABLED:
        return curated
    from app.services import benchmark_evidence
    covered = {r.scope for rows in live.values() for r in rows if r.metric == "quality"}
    published = {k: kept for k, rows in benchmark_evidence.records().items() if (kept := [r for r in rows if r.scope not in covered])}
    return {k: list(curated.get(k, [])) + published.get(k, []) for k in {*curated, *published}} if published else curated


def _live_or_snapshot():
    """The live registry when it holds evidence observations; otherwise the committed, dated snapshot (a deployment whose database was never imported, or an outage)."""
    from app.services.model_intel import snapshot_store
    from app.services.model_intel.store import RegistryStore
    live = None
    try:
        live = RegistryStore()
        if any(o["source_id"] in (epoch.SOURCE_ID, apimodels_snapshot.SOURCE_ID) for o in live.current_observations()):
            return live
    except Exception as exc:
        logger.warning("registry unavailable, using the committed evidence snapshot: %s", type(exc).__name__)
    if not snapshot_store.exists():
        return live
    if live is None:
        return snapshot_store.SnapshotStore()
    try:
        live.catalog_index()
        return snapshot_store.HybridStore(live)
    except Exception:
        return snapshot_store.SnapshotStore()


def merged_store(curated: Dict[str, List[EvidenceRecord]], store=None, now=time.monotonic) -> Dict[str, List[EvidenceRecord]]:
    """The curated store, plus research-benchmark and registry records when each is enabled. Never raises; never mutates ``curated``."""
    if not settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED:
        return _with_published(curated, {})
    with _lock:
        if _cache["store"] is not None and now() - _cache["at"] < TTL_SECONDS:
            extra = _cache["store"]
        else:
            extra = None
    if extra is None:
        try:
            from app.services.model_intel.store import RegistryStore
            s = store or _live_or_snapshot()
            catalogue = s.catalog_index()
            ids = {e.canonical_key: list(e.offering_ids) for e in catalogue}
            names = {e.canonical_key: e.name for e in catalogue}
            observed = s.current_observations()
            extra = {}
            for found in (to_records(s.current_benchmarks(), ids), epoch.to_records(observed, ids), apimodels.to_records(observed),
                          apimodels_snapshot.to_records(observed, ids, names),
                          snippet_metrics.model_records(ids, s.current_model_keys() if hasattr(s, "current_model_keys") else None),
                          product_evidence.records(observed, s.current_model_keys() if hasattr(s, "current_model_keys") else None)):
                for model_id, rows in found.items():
                    extra.setdefault(model_id, []).extend(rows)
            for model_id, rows in family_proxy.records(observed, ids, s.current_model_keys() if hasattr(s, "current_model_keys") else None, extra,
                                                  s.catalog_meta() if hasattr(s, "catalog_meta") else None).items():
                extra.setdefault(model_id, []).extend(rows)          # only where the model has no record of its own for that metric and task type
        except Exception as exc:                              # registry unavailable -> curated evidence only, honestly logged
            logger.warning("registry evidence bridge unavailable: %s", type(exc).__name__)
            return _with_published(curated, {})
        with _lock:
            _cache.update(at=now(), store=extra)
    curated = _with_published(curated, extra)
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


# ── per-request cost from measured usage ─────────────────────────────────────────────────────────────────────────
USAGE_COST_METHOD = "measured_usage_cost_v1: (median measured input tokens x input price + median measured output tokens x output price) / 1,000,000"


def usage_cost_records(candidates: Iterable[Any], usage: Dict[str, Dict[str, Any]]) -> Dict[str, List[EvidenceRecord]]:
    """model_id -> one cost record. Only for a candidate whose endpoint has no published unit prices (its own list price is already handled by the scorer),
    with a usable reference price AND enough measured requests. Cached-token prices are not applied: the log does not say which tokens were cached. Pure."""
    out: Dict[str, List[EvidenceRecord]] = {}
    for c in candidates:
        if c.input_price_per_million is not None and c.output_price_per_million is not None:
            continue
        u = usage.get(c.model_id)
        if not u or u.get("samples", 0) < MIN_SAMPLES or not u.get("input_tokens", 0) > 0 or not u.get("output_tokens", 0) > 0:
            continue
        for p in (c.registry or {}).get("prices") or []:
            i, o = p.get("input_price"), p.get("output_price")
            if p.get("valid_to") or p.get("unit") != "per_million_tokens" or p.get("currency") != "USD" or i is None or o is None or i < 0 or o < 0 or (i == 0 and o == 0):
                continue
            priced_on = str(p.get("verified_at") or p.get("valid_from") or "")[:10]
            dates = [d for d in (priced_on, str(u.get("last_at") or "")[:10]) if d]
            out[c.model_id] = [EvidenceRecord(
                metric="cost", value=(u["input_tokens"] * float(i) + u["output_tokens"] * float(o)) / 1_000_000, unit="USD/request (measured tokens x reference price)",
                source=str(p.get("attribution") or p.get("source") or "unnamed source"), tier=T1, model_id=c.model_id, date=min(dates) if dates else None, kind="pricing",
                method=USAGE_COST_METHOD, url=p.get("url"), sample_size=int(u["samples"]),
                rationale=f"Median of {u['samples']} measured requests ({u['input_tokens']:.0f} input, {u['output_tokens']:.0f} output tokens) in the last {u.get('window_days', 30)} days, "
                          f"priced at ${float(i):g} input and ${float(o):g} output per million tokens (a reference price, not this endpoint's price list). Not a billed amount."
                          + (f" Price basis: {p['note']}." if str(p.get("note") or "").startswith("price identical") else ""))]
            break
    return out


def load_usage(model_ids: List[str], loader=None) -> Dict[str, Dict[str, Any]]:
    try:
        if loader is None:
            from app.services import routing_log_store
            loader = routing_log_store.observed_usage
        return loader(model_ids)
    except Exception as exc:                                  # no usage data -> no cost record; never a guess
        logger.warning("measured usage unavailable: %s", type(exc).__name__)
        return {}
