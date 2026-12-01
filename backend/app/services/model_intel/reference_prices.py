"""Current model-level reference prices (Artificial Analysis) for the Model Pool and Model Inspect.

Display data only: it is added beside a model's own published price, never over it, and carries source, basis, verification date and the attribution the
source requires. One bulk read, cached; any failure leaves the pool exactly as it was.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, Iterable, Optional

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)
TTL_SECONDS = 300.0
FAILURE_TTL_SECONDS = 60.0
_cache: Dict[str, Any] = {"at": -1e12, "map": None, "ok": False}
_lock = threading.Lock()


def reset_cache() -> None:
    with _lock:
        _cache.update(at=-1e12, map=None, ok=False)


def to_map(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """canonical_key -> display record. A row with a missing price, or zero for both (not a verified free price), is left out."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        i, o = r.get("input_price"), r.get("output_price")
        if r.get("unit") != "per_million_tokens" or r.get("currency") != "USD" or i is None or o is None or (i == 0 and o == 0):
            continue
        verified = r.get("verified_at") or r.get("valid_from")
        out[r["canonical_key"]] = {"input_per_million": float(i), "output_per_million": float(o), "currency": "USD", "verified_at": str(verified)[:10] if verified else None,
                                   "source": r.get("attribution") or r.get("source"), "url": "https://artificialanalysis.ai", "basis": r.get("note") if str(r.get("note") or "").startswith("price identical") else "listed for this model"}
    return out


def current(loader=None) -> Dict[str, Dict[str, Any]]:
    if loader is None:
        if not (settings.REGISTRY_INTELLIGENCE_ENABLED and settings.DATABASE_URL and settings.CATALOG_PERSISTENCE_ENABLED):
            return {}
        with _lock:
            if _cache["map"] is not None and time.monotonic() - _cache["at"] < (TTL_SECONDS if _cache["ok"] else FAILURE_TTL_SECONDS):
                return _cache["map"]
    try:
        if loader is None:
            from app.services.model_intel.store import RegistryStore
            loader = RegistryStore().current_prices
        found, ok = to_map(loader()), True
    except Exception as exc:                                      # tables absent or database unreachable: report the class, never the connection string
        logger.warning("reference prices unavailable: %s", type(exc).__name__)
        found, ok = {}, False
    with _lock:
        _cache.update(at=time.monotonic(), map=found, ok=ok)
    return found


def attach(entries: list, prices: Optional[Dict[str, Dict[str, Any]]] = None) -> list:
    prices = current() if prices is None else prices
    if prices:
        for e in entries:
            key = (e.catalog or {}).get("canonical_key")
            if key in prices:
                e.reference_pricing = prices[key]
    return entries

