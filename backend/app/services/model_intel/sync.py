"""Registry sync orchestration. Network and DB are injected so the whole flow is testable without either.

AA sync:  client -> normalize.extract -> match against the existing catalogue -> RegistryStore.apply_aa (one transaction).
Incremental: if the AA payload hash equals the last stored hash, nothing is written (a skipped sync is recorded as such).
Gated by REGISTRY_INTELLIGENCE_ENABLED. Never raises on provider/API failure; returns a report with the honest status.
"""
from __future__ import annotations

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
    client = client or ArtificialAnalysisClient()
    try:
        res = client.fetch_free_models()
    except AAError as e:
        report = {"source": N.SOURCE_ID, "status": e.kind, "detail": str(e), "retry_after": e.retry_after}
        _save(store, "error", {"last_error": e.kind})
        return report
    prev = store.load_sync_state(N.SOURCE_ID) or {}
    if not force and prev.get("content_hash") == res.content_hash and res.complete:
        _save(store, "ok", {**{k: v for k, v in prev.items() if k != "status"}, "last_checked_unchanged": True})
        return {"source": N.SOURCE_ID, "status": "unchanged", "models": len(res.models), "requests": res.requests_made}
    facts: List[N.AAModelFacts] = [N.extract(r, res.intelligence_index_version) for r in res.models]
    catalog = store.catalog_index()
    slugs = store.creator_slugs()
    matches = {f.external_id: N.match(f, catalog, slugs) for f in facts}
    store.ensure_vocabulary()
    ev = store.add_evidence(source_id=N.SOURCE_ID, source_kind="api", url=AA_API_URL, content_hash=res.content_hash, attribution=ATTRIBUTION,
                            note=f"tier={res.tier}; pages={res.pages}; complete={res.complete}")
    creators = {f.creator_id: f.creator_name for f in facts}
    stats = store.apply_aa(facts, matches, ev, creators)
    _save(store, "ok" if res.complete else "partial", {"content_hash": res.content_hash, "models": len(facts), "complete": res.complete,
                                                      "rate_limit_remaining": res.rate_limit.remaining})
    return {"source": N.SOURCE_ID, "status": "ok" if res.complete else "partial", "models": len(facts), "rejected": res.rejected,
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
    ev = store.add_evidence(source_id=adapter.source_id, source_kind="api", url=adapter.api_url, content_hash=None, note=f"{len(res.models)} models listed")
    linked = 0
    for m in res.models:
        ck = by_offer.get(m.model_id)
        if not ck:
            continue
        linked += 1
        if m.capabilities:
            store.set_capabilities(ck, adapter.source_id, ev, m.capabilities)
        for scope in {s for _, s in m.languages}:
            store.set_languages(ck, adapter.source_id, ev, scope, [t for t, s in m.languages if s == scope])
    return {"provider": adapter.provider, "status": "ok", "listed": len(res.models), "linked_to_catalogue": linked, "rejected": res.rejected, **d}


def _save(store, status: str, data: Dict[str, Any]) -> None:
    try:
        store.save_sync_state(N.SOURCE_ID, status, data)
    except Exception:                                       # state is best-effort; never mask the sync result
        pass
