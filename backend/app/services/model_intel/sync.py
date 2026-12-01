"""Registry sync orchestration. Network and DB are injected so the whole flow is testable without either.

AA sync:  client -> normalize.extract -> match against the existing catalogue -> RegistryStore.apply_aa (one transaction).
Incremental: if the AA payload hash equals the last stored hash, nothing is written (a skipped sync is recorded as such).
Gated by REGISTRY_INTELLIGENCE_ENABLED. Never raises on provider/API failure; returns a report with the honest status.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.services.model_intel import normalize as N
from app.services.model_intel import apimodels, apimodels_snapshot, epoch, epoch_models, observations
from app.services.model_intel.aa_client import ATTRIBUTION, AAError, ArtificialAnalysisClient
from app.services.model_intel.adapters.base import AdapterError, ProviderAdapter
from app.services.model_intel.vocab import ELEVENLABS_FLAGS

AA_API_URL = "https://artificialanalysis.ai/api/v2/language/models/free"


def enabled() -> bool:
    return bool(settings.REGISTRY_INTELLIGENCE_ENABLED)


def sync_artificial_analysis(store, client: Optional[ArtificialAnalysisClient] = None, *, force: bool = False) -> Dict[str, Any]:
    if not enabled() and not force:
        return {"source": N.SOURCE_ID, "status": "disabled", "detail": "REGISTRY_INTELLIGENCE_ENABLED is false"}
    prev = store.load_sync_state(N.SOURCE_ID) or {}
    current_rules = str(prev.get("content_hash") or "").startswith(N.MATCHER_VERSION + ":")
    age = _age_seconds(prev.get("last_success_at"))
    if not force and current_rules and prev.get("status") == "ok" and age is not None and age < settings.AA_CACHE_SECONDS:
        return {"source": N.SOURCE_ID, "status": "fresh", "models": prev.get("models"), "requests": 0, "age_seconds": int(age)}   # spends no quota
    client = client or ArtificialAnalysisClient()
    try:
        res = client.fetch_free_models()
    except AAError as e:
        report = {"source": N.SOURCE_ID, "status": e.kind, "detail": str(e), "retry_after": e.retry_after}
        _save(store, "error", {"last_error": e.kind})
        return report
    if not res.complete:
        # An incomplete listing is not published: ambiguity is judged over the WHOLE list, so a partial one could attach a variant the full list would not.
        _save(store, "error", {"last_error": "incomplete_listing"})
        return {"source": N.SOURCE_ID, "status": "incomplete", "models": len(res.models), "requests": res.requests_made, "rate_limit_remaining": res.rate_limit.remaining,
                "detail": "nothing was published; the previous data stays current"}
    stamp = f"{N.MATCHER_VERSION}:{res.content_hash}"
    unchanged = not force and prev.get("content_hash") == stamp
    if unchanged and not hasattr(store, "confirm_listing"):
        _save(store, "ok", {**{k: v for k, v in prev.items() if k != "status"}, "last_checked_unchanged": True})
        return {"source": N.SOURCE_ID, "status": "unchanged", "models": len(res.models), "requests": res.requests_made}
    facts: List[N.AAModelFacts] = [N.extract(r, res.intelligence_index_version) for r in res.models]
    catalog = store.catalog_index()
    slugs = store.creator_slugs()
    matches = N.match_all(facts, catalog, slugs)
    family = N.family_prices(facts, catalog, slugs, matches)
    store.ensure_vocabulary()
    ev = store.add_evidence(source_id=N.SOURCE_ID, source_kind="api", url=AA_API_URL, content_hash=res.content_hash, attribution=ATTRIBUTION,
                            note=f"tier={res.tier}; pages={res.pages}; complete={res.complete}")
    extra: Dict[str, Any] = {}
    if family:
        extra = {"family": family, "family_evidence_id": store.add_evidence(source_id=N.SOURCE_ID, source_kind="api", url=AA_API_URL, content_hash=res.content_hash,
                                                                            attribution=ATTRIBUTION, note=N.FAMILY_PRICE_BASIS)}
    creators = {f.creator_id: f.creator_name for f in facts}
    stats = (store.confirm_listing if unchanged else store.apply_aa)(facts, matches, ev, creators, **extra)
    if hasattr(store, "record_observations"):
        try:
            stats = {**stats, **store.record_observations(N.SOURCE_ID, observations.from_artificial_analysis(res.models, matches, family, res.intelligence_index_version), complete=res.complete)}
        except Exception as exc:                          # observations are registry detail: their failure never discards the facts already written
            stats = {**stats, "observations": f"failed: {type(exc).__name__}"}
    _save(store, "ok", {"content_hash": stamp, "models": len(facts)})
    return {"source": N.SOURCE_ID, "status": "unchanged" if unchanged else "ok", "models": len(facts), "rejected": res.rejected,
            "requests": res.requests_made, "rate_limit_remaining": res.rate_limit.remaining, **stats}


def sync_provider(store, adapter: ProviderAdapter) -> Dict[str, Any]:
    """Record provider-API facts that map unambiguously onto catalogue models (capabilities/languages). Never creates catalogue models."""
    d = adapter.describe()
    try:
        res = adapter.list_models()
    except AdapterError as e:
        return {"provider": adapter.provider, "status": e.kind, **d}
    catalog = store.catalog_index()
    by_offer = {oid: e.canonical_key for e in catalog if e.developer_slug == adapter.developer_slug for oid in e.offering_ids}
    store.ensure_vocabulary()
    listing = hashlib.sha256(json.dumps(sorted((m.model_id, sorted(m.capabilities.items()), sorted(m.languages)) for m in res.models), default=str).encode()).hexdigest()
    ev = store.evidence_for(source_id=adapter.source_id, source_kind="api", url=adapter.api_url, content_hash=listing)
    caps_rows, lang_rows, linked, asserted = [], [], 0, {}
    for m in res.models:
        ck = by_offer.get(m.model_id)
        if not ck:
            continue                                                  # unlinked listings never create or publish catalogue models
        linked += 1
        for capability, status in m.capabilities.items():
            level = "provider_documented" if status != "unknown" else "unknown"
            caps_rows.append((ck, capability, adapter.source_id, status, level, list(m.input_modalities), list(m.output_modalities), ev, None))
            asserted.setdefault((ck, adapter.source_id), set()).add(capability)
        for tag, scope in m.languages:                                # a language belongs to the capability whose scope the provider gave
            capability = {"speech_output": "text-to-speech", "speech_input": "speech-to-text"}.get(scope)
            if capability and m.capabilities.get(capability) == "supported":
                lang_rows.append((ck, capability, tag, "output" if scope == "speech_output" else "input", adapter.source_id, "provider_documented", ev))
    store.upsert_capabilities(caps_rows)
    store.upsert_capability_languages(lang_rows)
    return {"provider": adapter.provider, "status": "ok", "listed": len(res.models), "linked_to_catalogue": linked, "rejected": res.rejected, **d}


def sync_openrouter_observations(catalog_store, registry_store) -> Dict[str, Any]:
    """Keep what the catalogue's OpenRouter source last reported (no request is made here). Listings are closed only if that refresh was complete."""
    state = catalog_store.load()
    source = state.sources.get("openrouter")
    rows = observations.from_openrouter(state)
    if not rows:
        return {"source": "openrouter", "status": "partial", "detail": "no OpenRouter listing carries source values yet; refresh the catalogue's openrouter source first", "listed": 0}
    result = registry_store.record_observations("openrouter", rows, complete=bool(source and source.status == "ok"))
    return {"source": "openrouter", "status": "ok" if "observations_new" in result else "failed", "listed": len(rows), **result}


def _evidence_changed() -> None:
    from app.services.model_intel import bridge, discovery_view
    bridge.reset_cache()
    discovery_view.reset_cache()


def _newest(rows, field: str) -> str:
    return max((str(r["observation"].get(field) or "")[:10] for r in rows), default="")


def sync_epoch(registry_store, fetch=None, fetch_models=None, *, force: bool = False) -> Dict[str, Any]:
    """Benchmark results and the model table, together. Used by the schedule (live downloads) and for a supplied snapshot (``import_epoch_snapshot``).
    Both files are read before anything is written; a problem with either leaves the stored data untouched. A snapshot older than what is stored is
    refused, so importing an old file can never replace newer results. Re-importing the same data only re-confirms it; changed rows keep their history."""
    try:
        archive = (fetch or epoch.fetch)()
        results = epoch.parse(archive)
        links = epoch_models.version_links(archive)
        table = (fetch_models or (lambda: epoch_models.parse(epoch_models.fetch())))()
    except epoch.EpochError as exc:
        return {"source": epoch.SOURCE_ID, "status": "failed", "error": str(exc)}
    catalog, developers = registry_store.catalog_index(), registry_store.creator_slugs()
    rows = epoch.observations(results, catalog, developers)
    models = epoch_models.observations(table, catalog, developers, links)
    stored = registry_store.current_observations()
    for source, incoming, field in ((epoch.SOURCE_ID, rows, "evaluated_at"), (epoch_models.SOURCE_ID, models, "last_modified")):
        have = _newest([r for r in stored if r["source_id"] == source], field)
        if not force and have and _newest(incoming, field) < have:
            return {"source": epoch.SOURCE_ID, "status": "older_snapshot", "detail": f"{source} already holds data up to {have}; this snapshot ends {_newest(incoming, field) or 'with no date'}. Nothing was written."}
    saved = registry_store.record_observations(epoch.SOURCE_ID, rows, complete=True)
    saved_models = registry_store.record_observations(epoch_models.SOURCE_ID, models, complete=True)
    _evidence_changed()
    good = "observations_new" in saved and "observations_new" in saved_models
    return {"source": epoch.SOURCE_ID, "status": "ok" if good else "failed", "listed": len(rows), "matched": sum(r["match_status"] == "matched" for r in rows),
            "data_up_to": _newest(rows, "evaluated_at"), "model_table": {"listed": len(models), "matched": sum(r["match_status"] == "matched" for r in models), **saved_models}, **saved}


def import_epoch_snapshot(registry_store, benchmarks, model_table, *, force: bool = False) -> Dict[str, Any]:
    """The same import from supplied files: the benchmark zip (or the folder it unpacks to) and the model table CSV."""
    return sync_epoch(registry_store, fetch=lambda: epoch.read_snapshot(benchmarks), fetch_models=lambda: epoch_models.read_file(model_table), force=force)


def import_apimodels_snapshot(registry_store, path) -> Dict[str, Any]:
    """The supplied APIMODELS table (Markdown), matched to existing catalogue models only. Nothing is fetched. Re-importing the same file changes nothing;
    a later snapshot closes superseded rows and keeps them as history."""
    try:
        date, rows = apimodels_snapshot.read_file(path)
    except apimodels_snapshot.SnapshotError as exc:
        return {"source": apimodels_snapshot.SOURCE_ID, "status": "failed", "error": str(exc)}
    have = max((o["observation"].get("snapshot_date") or "" for o in registry_store.current_observations() if o["source_id"] == apimodels_snapshot.SOURCE_ID), default="")
    if have and date < have:
        return {"source": apimodels_snapshot.SOURCE_ID, "status": "older_snapshot", "detail": f"the registry already holds the {have} snapshot; this one is {date}. Nothing was written."}
    saved_rows = apimodels_snapshot.observations(rows, registry_store.catalog_index())
    saved = registry_store.record_observations(apimodels_snapshot.SOURCE_ID, saved_rows, complete=True)
    _evidence_changed()
    count = lambda s: sum(r["match_status"] == s for r in saved_rows)
    return {"source": apimodels_snapshot.SOURCE_ID, "status": "ok" if "observations_new" in saved else "failed", "snapshot_date": date, "listed": len(rows),
            "matched": count("matched"), "ambiguous": count("ambiguous"), "unmatched": count("unmatched"), **saved}


def sync_apimodels(registry_store, fetch=None) -> Dict[str, Any]:
    if not settings.APIMODELS_PERMISSION_CONFIRMED:
        return {"source": apimodels.SOURCE_ID, "status": "not_permitted", "detail": "The site's terms require written permission; no request was made."}
    try:
        rows = apimodels.observations(apimodels.parse((fetch or apimodels.fetch)()))
    except apimodels.ApiModelsError as exc:
        return {"source": apimodels.SOURCE_ID, "status": "failed", "error": str(exc)}
    stored = registry_store.record_observations(apimodels.SOURCE_ID, rows, complete=True)
    _evidence_changed()
    return {"source": apimodels.SOURCE_ID, "status": "ok" if "observations_new" in stored else "failed", "listed": len(rows), **stored}


SOURCES = ("artificial_analysis", "providers", "official_docs", "catalog_metadata", "openrouter_observations", "epoch_ai", "apimodels")


def run_all(registry_store, catalog_store, sources=SOURCES) -> List[Dict[str, Any]]:
    """Every requested ingestion step, in dependency order. A failing step is reported and never stops or rolls back the others."""
    from app.services.model_intel import capability_registry as CR
    from app.services.model_intel.adapters.providers import ALL_ADAPTERS
    steps = []
    if "artificial_analysis" in sources:
        steps.append(("artificial_analysis", lambda: sync_artificial_analysis(registry_store)))
    if "providers" in sources:
        steps += [(c.provider, (lambda cls: lambda: sync_provider(registry_store, cls()))(c)) for c in ALL_ADAPTERS]
    if "official_docs" in sources:
        steps.append(("official_docs", lambda: CR.ingest_official_docs(catalog_store, registry_store)))
    if "catalog_metadata" in sources:
        steps.append(("catalog_metadata", lambda: CR.ingest_catalog_metadata(catalog_store, registry_store)))
    if "openrouter_observations" in sources:
        steps.append(("openrouter_observations", lambda: sync_openrouter_observations(catalog_store, registry_store)))
    if "epoch_ai" in sources:
        steps.append(("epoch_ai", lambda: sync_epoch(registry_store)))
    if "apimodels" in sources:
        steps.append(("apimodels", lambda: sync_apimodels(registry_store)))
    if "artificial_analysis" in sources:
        steps.append(("benchmarked_capabilities", lambda: CR.ingest_benchmarked_capabilities(registry_store)))
    try:
        registry_store.status_counts()              # every registry table must exist BEFORE anything (including catalogue records) is written
    except Exception as exc:
        return [{"source": "preflight", "status": "failed", "error": type(exc).__name__, "detail": "registry tables are not available; apply the registry migrations"}]
    out = []
    for name, step in steps:
        try:
            out.append(step())
        except Exception as exc:                            # the class only: messages can contain connection details
            out.append({"source": name, "status": "failed", "error": type(exc).__name__})
        if name in ("epoch_ai", "apimodels") and out[-1]["status"] != "not_permitted":          # the scheduler records its own runs; a manual run is recorded here
            good = out[-1]["status"] == "ok"
            try:
                registry_store.save_sync_state(f"registry:{name}", "ok" if good else "error", {"models": out[-1].get("listed") or 0, "last_error": None if good else out[-1].get("error")})
            except Exception:
                pass
    return out


def _age_seconds(value: Optional[str]) -> Optional[float]:
    return _age_seconds_at(value, datetime.now(timezone.utc))


def _age_seconds_at(value: Optional[str], now: datetime) -> Optional[float]:
    try:
        return (now - datetime.fromisoformat(value)).total_seconds() if value else None
    except (TypeError, ValueError):
        return None


def _save(store, status: str, data: Dict[str, Any]) -> None:
    try:
        store.save_sync_state(N.SOURCE_ID, status, data)
    except Exception:                                       # state is best-effort; never mask the sync result
        pass
