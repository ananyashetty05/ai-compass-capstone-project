"""Model-intelligence registry API: variants, capabilities, languages, evidence, benchmarks, candidate matching and sync.

Reads are public (like the catalogue API) and expose model metadata only. Synchronisation needs the registry admin token AND
REGISTRY_INTELLIGENCE_ENABLED. No response contains a key, a connection string or upstream error text.
"""
from __future__ import annotations

import hmac
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.routes.models import require_registry_admin
from app.core.config import settings
from app.core.logging import get_logger
from app.services.model_intel import capability_registry as CR
from app.services.model_intel import languages as L
from app.services.model_intel import scheduler
from app.services.model_intel import sync as sync_mod
from app.services.task_eval import evidence as task_evidence
from app.services.model_intel.aa_client import ATTRIBUTION
from app.services.model_intel.vocab import CAPABILITIES
from app.services.routing_engine import registry_discovery, requirements, understanding

router = APIRouter()
logger = get_logger(__name__)


def _snapshot() -> registry_discovery.Snapshot:
    try:
        return registry_discovery.snapshot()
    except registry_discovery.RegistryDown as exc:
        raise HTTPException(503, f"The model registry is unavailable: {exc}.") from None


def _store():
    from app.services.model_intel.store import RegistryStore, RegistryUnavailable
    try:
        return RegistryStore()
    except RegistryUnavailable:
        raise HTTPException(503, "The model registry is not configured.") from None


def _db_read(fn):
    try:
        return fn()
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("registry read failed: %s", type(exc).__name__)
        raise HTTPException(503, "The model registry could not be read.") from None


def _summary(key: str, view, caps: dict) -> dict:
    return {"canonical_key": key, "model_name": view.model_name, "developer": view.developer, "provider": view.provider, "endpoint_model_id": view.model_id,
            "capabilities": {c: {"status": r["status"], "verification": r["verification"],
                                 "languages": {d: sorted(t) for d, t in r["languages"].items() if t}} for c, r in sorted(caps.items())}}


@router.get("/registry/capabilities")
def capability_vocabulary():
    return {"capabilities": [{"key": k, "label": v[0], "definition": v[1]} for k, v in CAPABILITIES.items()],
            "verification_levels": ["provider_documented", "internally_tested", "independently_benchmarked", "third_party_reported", "unknown", "disputed"],
            "satisfy_routing_requirements": sorted(CR.VERIFIED)}


@router.get("/registry/variants")
def list_variants(capability: Optional[str] = Query(None, max_length=60), language: Optional[str] = Query(None, max_length=20), developer: Optional[str] = Query(None, max_length=40),
                  verification: Optional[str] = Query(None, max_length=40), q: Optional[str] = Query(None, max_length=80), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    snap = _snapshot()
    tag = L.primary(language) if language else None
    rows = []
    for key in sorted(snap.capabilities):
        view, caps = snap.models.get(key), snap.capabilities[key]
        if view is None or (developer and key.split(":", 1)[0] != developer.lower()) or (q and q.lower() not in f"{view.model_name} {key}".lower()):
            continue
        wanted = {capability: caps[capability]} if capability and capability in caps else ({} if capability else caps)
        wanted = {c: r for c, r in wanted.items() if not verification or r["verification"] == verification}
        if tag:                                              # a language filters on the SAME capability that is being asked about
            wanted = {c: r for c, r in wanted.items() if any(L.primary(t) == tag for d in r["languages"].values() for t in d)}
        if wanted:
            rows.append(_summary(key, view, caps))
    return {"total": len(rows), "limit": limit, "offset": offset, "items": rows[offset: offset + limit], "catalogue_version": snap.version}


@router.get("/registry/variants/detail")
def variant_detail(key: str = Query(..., min_length=3, max_length=200)):
    snap = _snapshot()
    view = snap.models.get(key)
    if view is None or key not in snap.capabilities:
        raise HTTPException(404, "This model variant has no registry records.")
    prices = _db_read(lambda: _store().prices_for(key))
    return {**_summary(key, view, snap.capabilities[key]), "capability_records": snap.capabilities[key],
            "endpoints": (view.catalog or {}).get("offerings", []), "lifecycle": {"status": view.lifecycle_status, "retires_at": view.retires_at},
            "benchmarks": snap.benchmarks.get(key, []), "price_history": prices, "benchmark_attribution": ATTRIBUTION}


@router.get("/registry/matches")
def identity_matches(status: Optional[str] = Query(None, pattern="^(matched|candidate|rejected)$"), limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0)):
    """External (Artificial Analysis) identities, including unattached candidates and their suggested catalogue matches for human review."""
    return {"items": _db_read(lambda: _store().external_ids(status, limit, offset)), "attribution": ATTRIBUTION}


@router.get("/registry/sync/status")
def sync_status():
    counts = _db_read(lambda: _store().status_counts())
    return {"sync_enabled": bool(settings.REGISTRY_INTELLIGENCE_ENABLED), "pool_source": settings.POOL_SOURCE, "available_steps": list(sync_mod.SOURCES),
            "cron_configured": bool(settings.CRON_SECRET), "health": scheduler.health(counts["sources"]), **counts}


@router.get("/registry/evaluations")
def evaluations(key: Optional[str] = Query(None, max_length=200), task: Optional[str] = Query(None, max_length=40), limit: int = Query(100, ge=1, le=200)):
    """Task-evaluation runs, including pending and incomplete ones (which carry a reason and no metrics)."""
    return {"items": _db_read(lambda: _store().eval_runs(key, task, limit)), "min_cases_to_rank": task_evidence.MIN_CASES_TO_RANK}


@router.get("/registry/cron")
def cron(authorization: Optional[str] = Header(default=None)):
    """Invoked by Vercel Cron (GET + ``Authorization: Bearer $CRON_SECRET``). Runs only steps that are due. 502 when every attempted step failed."""
    secret = settings.CRON_SECRET
    if not secret:
        raise HTTPException(503, "Cron is not configured on this deployment.")
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not supplied or not hmac.compare_digest(supplied.encode(), secret.encode()):
        raise HTTPException(401, "Invalid cron credential.")
    if not settings.REGISTRY_INTELLIGENCE_ENABLED:
        return {"status": "disabled", "steps": []}
    from app.services.catalog import registry as catalog_registry
    from app.services.catalog.store import PgStore
    if not catalog_registry.persistence_enabled():
        raise HTTPException(503, "Catalogue persistence is not enabled.")
    report = scheduler.run(_store(), PgStore(), time_budget_seconds=settings.CATALOG_REFRESH_TIME_BUDGET_SECONDS)
    catalog_registry.invalidate()
    registry_discovery.reset_cache()
    if report["status"] == "failed":
        return JSONResponse(report, status_code=502)
    return report


class CandidateQuery(BaseModel):
    query: str = Field(min_length=1, max_length=8000)


@router.post("/registry/candidates")
def candidates(body: CandidateQuery):
    """What the routing pipeline's registry stage would consider for a query (before user preferences, filtering and ER-PCR). Nothing is stored or executed."""
    try:
        profile = understanding.analyze(body.query)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    found = registry_discovery.discover(requirements.derive(body.query, profile))
    return found.report(found.usable)


class SyncRequest(BaseModel):
    sources: List[str] = Field(default_factory=lambda: list(sync_mod.SOURCES), min_length=1, max_length=len(sync_mod.SOURCES))


@router.post("/registry/sync")
def run_sync(body: SyncRequest, _: str = Depends(require_registry_admin)):
    if set(body.sources) - set(sync_mod.SOURCES):
        raise HTTPException(422, f"Unknown source. Choose from: {', '.join(sync_mod.SOURCES)}.")
    if not settings.REGISTRY_INTELLIGENCE_ENABLED:
        raise HTTPException(503, "Registry synchronisation is disabled (REGISTRY_INTELLIGENCE_ENABLED is false).")
    from app.services.catalog import registry as catalog_registry
    from app.services.catalog.store import PgStore
    if not catalog_registry.persistence_enabled():
        raise HTTPException(503, "Catalogue persistence is not enabled.")
    reports = sync_mod.run_all(_store(), PgStore(), tuple(body.sources))
    catalog_registry.invalidate()
    registry_discovery.reset_cache()
    return {"reports": reports}
