"""Scheduled registry refresh (Vercel Cron -> GET /api/v1/registry/cron; or ``scripts/registry_sync.py scheduled``).

* one run at a time (transaction-scoped advisory lock, safe behind the Neon pooler);
* each step runs only when due, keeps its own state in ``catalog_sources`` and fails on its own;
* failures back off; quota, credential and permission failures of Artificial Analysis wait a full day rather than spend more requests;
* a time budget defers remaining steps to the next run (the stalest step goes first, so none is starved);
* nothing here deletes history, and incomplete retrievals are not published (see sync.py and capability_registry.py).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.logging import get_logger
from app.services.model_intel import capability_registry as CR
from app.services.model_intel import normalize as N
from app.services.model_intel import sync as S
from app.services.model_intel.adapters.providers import ALL_ADAPTERS

logger = get_logger(__name__)
DAY = 24 * 3600
DUE_SLACK = 0.9                       # a daily cron fires a few minutes early or late; 90% of the interval counts as due
RETRY_BASE = 15 * 60
LONG_WAIT_ERRORS = {"rate_limited", "auth", "forbidden"}
OK_STATUSES = {"ok", "unchanged", "fresh"}


def state_id(step: str) -> str:
    return N.SOURCE_ID if step == "artificial_analysis" else f"registry:{step}"


def intervals() -> Dict[str, int]:
    return {"artificial_analysis": max(settings.AA_CACHE_SECONDS, DAY), "official_docs": DAY, "catalog_metadata": DAY, "openrouter_observations": DAY // 2, "epoch_ai": DAY, "apimodels": DAY, **{f"provider_{c.developer_slug}": DAY // 2 for c in ALL_ADAPTERS}}


def wait_seconds(state: Optional[Dict[str, Any]], interval: int) -> float:
    """How long after the LAST ATTEMPT this step may run again."""
    if not state or not state.get("last_attempt_at"):
        return 0
    failures = int(state.get("consecutive_failures") or 0)
    if not failures:
        return interval * DUE_SLACK
    if state.get("last_error") in LONG_WAIT_ERRORS:
        return DAY * DUE_SLACK
    return min(RETRY_BASE * 2 ** (failures - 1), interval * DUE_SLACK)


def seconds_until_due(state: Optional[Dict[str, Any]], interval: int, now: datetime) -> float:
    age = S._age_seconds_at((state or {}).get("last_attempt_at"), now)
    return 0 if age is None else max(0.0, wait_seconds(state, interval) - age)


def steps(registry_store, catalog_store) -> List[Tuple[str, Callable[[], Dict[str, Any]], Optional[str]]]:
    """(name, run, name of the key setting it needs or None)."""
    out: List[Tuple[str, Callable, Optional[str]]] = [("artificial_analysis", lambda: S.sync_artificial_analysis(registry_store), "ARTIFICIAL_ANALYSIS_API_KEY")]
    out += [(f"provider_{c.developer_slug}", (lambda cls: lambda: S.sync_provider(registry_store, cls()))(c), c.key_setting) for c in ALL_ADAPTERS]
    out += [("openrouter_observations", lambda: S.sync_openrouter_observations(catalog_store, registry_store), None),
            ("epoch_ai", lambda: S.sync_epoch(registry_store), None),
            ("apimodels", lambda: S.sync_apimodels(registry_store), "APIMODELS_PERMISSION_CONFIRMED"),
            ("official_docs", lambda: CR.ingest_official_docs(catalog_store, registry_store), None),
            ("catalog_metadata", lambda: CR.ingest_catalog_metadata(catalog_store, registry_store), None)]
    return out


def run(registry_store, catalog_store, *, now: Optional[datetime] = None, time_budget_seconds: float = 45.0, force: bool = False, plan=None,
        clock: Callable[[], float] = time.monotonic) -> Dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if not settings.REGISTRY_INTELLIGENCE_ENABLED:
        return {"status": "disabled", "steps": []}
    try:
        registry_store.status_counts()
    except Exception as exc:
        return {"status": "failed", "steps": [{"step": "preflight", "status": "failed", "error": type(exc).__name__, "detail": "registry tables are not available"}]}
    with registry_store.try_lock() as acquired:
        if not acquired:
            return {"status": "skipped", "detail": "another registry refresh is running", "steps": []}
        started, every = clock(), intervals()
        todo = plan if plan is not None else steps(registry_store, catalog_store)
        states = {name: registry_store.source_state(state_id(name)) for name, _, _ in todo}
        todo = sorted(todo, key=lambda s: (states[s[0]] or {}).get("last_attempt_at") or "")
        reports: List[Dict[str, Any]] = []
        for name, action, key in todo:
            if key and not getattr(settings, key, ""):
                reports.append({"step": name, "status": "not_configured", "needs": key})                  # no request, no failure count
                continue
            wait = 0 if force else seconds_until_due(states[name], every.get(name, DAY), now)
            if wait > 0:
                reports.append({"step": name, "status": "not_due", "due_in_seconds": int(wait)})
                continue
            if clock() - started > time_budget_seconds:
                reports.append({"step": name, "status": "deferred", "detail": "time budget used; runs next time"})
                continue
            try:
                result = action()
            except Exception as exc:                                                                     # one step never stops the others
                result = {"status": "failed", "error": type(exc).__name__}
            status = result.get("status", "failed")
            if name != "artificial_analysis":                                                            # AA records its own state (with its payload hash)
                good = status in OK_STATUSES or status == "partial"
                try:
                    registry_store.save_sync_state(state_id(name), "ok" if status in OK_STATUSES else ("partial" if good else "error"),
                                                   {"models": result.get("documented_models") or result.get("claims") or result.get("listed") or 0,
                                                    "last_error": None if good else (result.get("error") or status)})
                except Exception as exc:
                    logger.warning("could not record registry sync state: %s", type(exc).__name__)
            if status not in OK_STATUSES:
                logger.warning("registry sync step %s finished with status %s", name, status)
            reports.append({"step": name, **{k: v for k, v in result.items() if k not in ("api_fields", "needs_manual_or_official_docs", "api_url")}})
        attempted = [r for r in reports if r["status"] not in ("not_configured", "not_due", "deferred")]
        bad = [r for r in attempted if r["status"] not in OK_STATUSES]
        overall = "failed" if attempted and len(bad) == len(attempted) else ("partial" if bad else "ok")
        return {"status": overall, "attempted": len(attempted), "steps": reports}


def health(source_rows: List[Dict[str, Any]], now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Per-step visibility: state, failures, when it may next run and whether its data is overdue."""
    now = now or datetime.now(timezone.utc)
    by_id = {r["source_id"]: r for r in source_rows}
    out = []
    for name, interval in intervals().items():
        key = "ARTIFICIAL_ANALYSIS_API_KEY" if name == "artificial_analysis" else "APIMODELS_PERMISSION_CONFIRMED" if name == "apimodels" else next((c.key_setting for c in ALL_ADAPTERS if name == f"provider_{c.developer_slug}"), None)
        st = by_id.get(state_id(name))
        if key and not getattr(settings, key, ""):
            out.append({"step": name, "state": "not_configured", "needs": key})
            continue
        success_age = S._age_seconds_at((st or {}).get("last_success_at"), now)
        state = "never_run" if not st else ("failing" if int(st.get("consecutive_failures") or 0) else ("overdue" if success_age is None or success_age > 2 * interval else "healthy"))
        out.append({"step": name, "state": state, "last_status": (st or {}).get("status"), "last_attempt_at": (st or {}).get("last_attempt_at"),
                    "last_success_at": (st or {}).get("last_success_at"), "last_error": (st or {}).get("last_error"),
                    "consecutive_failures": int((st or {}).get("consecutive_failures") or 0), "due_in_seconds": int(seconds_until_due(st, interval, now))})
    return out
