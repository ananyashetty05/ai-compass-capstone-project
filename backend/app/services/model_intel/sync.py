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
    if not force and prev.get("content_hash") == stamp:
        _save(store, "ok", {**{k: v for k, v in prev.items() if k != "status"}, "last_checked_unchanged": True})
        return {"source": N.SOURCE_ID, "status": "unchanged", "models": len(res.models), "requests": res.requests_made}
    facts: List[N.AAModelFacts] = [N.extract(r, res.intelligence_index_version) for r in res.models]
    catalog = store.catalog_index()
    slugs = store.creator_slugs()
    matches = N.match_all(facts, catalog, slugs)
    store.ensure_vocabulary()
    ev = store.add_evidence(source_id=N.SOURCE_ID, source_kind="api", url=AA_API_URL, content_hash=res.content_hash, attribution=ATTRIBUTION,
                            note=f"tier={res.tier}; pages={res.pages}; complete={res.complete}")
    creators = {f.creator_id: f.creator_name for f in facts}
    stats = store.apply_aa(facts, matches, ev, creators)
    _save(store, "ok", {"content_hash": stamp, "models": len(facts)})
    return {"source": N.SOURCE_ID, "status": "ok", "models": len(facts), "rejected": res.rejected,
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


SOURCES = ("artificial_analysis", "providers", "official_docs", "catalog_metadata")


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
