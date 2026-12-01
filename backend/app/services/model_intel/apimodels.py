"""APIMODELS 30-day success rates: a connector that makes NO request unless the project has the site's written permission.

Checked 2026-12-01: the figures are published only on a web page (https://apimodels.app/reliability); the documented API has no endpoint for them, and the
terms (section 6) say "You may not scrape, reverse-engineer or resell the Platform service itself without written permission". Set
APIMODELS_PERMISSION_CONFIRMED=true only once that permission exists.

What the figure is: successes / (successes + failures) of finished calls THROUGH THIS GATEWAY over a stated 30-day window, caller-side failures left out.
Only models with at least 200 calls AND a rate of at least 98% are listed, so absence says nothing, and no exact call count is given. It describes the
gateway's own offering, never the same model at another provider, so its evidence is keyed ``apimodels:<id>``. No such offering is a routing candidate
today; until one is, the figure can only be shown.
"""
from __future__ import annotations

import html
import re
from typing import Any, Dict, Iterable, List, Optional

import httpx

from app.core.config import settings
from app.services.model_intel.observations import _row
from app.services.routing_engine.evidence import T2, EvidenceRecord

SOURCE_ID = "apimodels"
URL = "https://apimodels.app/reliability"
GATEWAY = "apimodels"
LIMITS = "Measured through the APIMODELS gateway only. Only models with at least 200 calls and a rate of 98% or more are listed; the exact call count is not published."
_WINDOW = re.compile(r"(20\d\d-\d\d-\d\d) to (20\d\d-\d\d-\d\d)")
_ROW = re.compile(r'<tr[^>]*>\s*<td[^>]*>\s*<a[^>]*href="/models/([^"/?#]+)"[^>]*>([^<]+)</a>\s*</td>\s*<td[^>]*>\s*(\d{1,3}(?:\.\d+)?)\s*%\s*</td>')


class ApiModelsError(Exception):
    """``str`` is a short safe kind."""


def fetch(client: Optional[httpx.Client] = None) -> str:
    if not settings.APIMODELS_PERMISSION_CONFIRMED:
        raise ApiModelsError("permission_required")
    own = client is None
    http = client or httpx.Client(timeout=30, headers={"User-Agent": "model-registry-sync"})
    try:
        r = http.get(URL)
        if r.status_code != 200:
            raise ApiModelsError("rate_limited" if r.status_code == 429 else "http_error")
        return r.text
    except httpx.HTTPError as exc:
        raise ApiModelsError("network") from exc
    finally:
        if own:
            http.close()


def parse(page: str) -> List[Dict[str, Any]]:
    """Rows with the gateway's own model id (from the row's link, never its display name). No window or no rows means the page changed: nothing is returned."""
    window = _WINDOW.search(page)
    found = [(i, html.unescape(n).strip(), float(p)) for i, n, p in _ROW.findall(page)]
    if not window or not found:
        raise ApiModelsError("schema_changed")
    return [{"gateway_model_id": i, "name": n, "success_percent": p, "window_start": window[1], "window_end": window[2], "gateway": GATEWAY, "limits": LIMITS}
            for i, n, p in found if 0 <= p <= 100]


def observations(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kept under the gateway's own id and linked to no catalogue model: no catalogue offering is served by this gateway."""
    return [_row(SOURCE_ID, r["gateway_model_id"], None, "unmatched", "a gateway's own offering; its reliability is not transferred to other providers",
                 r["name"], None, r) for r in rows]


def to_records(rows: Iterable[Dict[str, Any]]) -> Dict[str, List[EvidenceRecord]]:
    out: Dict[str, List[EvidenceRecord]] = {}
    for r in rows:
        if r["source_id"] != SOURCE_ID:
            continue
        o = r["observation"]
        key = f"{GATEWAY}:{o['gateway_model_id']}"
        out[key] = [EvidenceRecord(metric="reliability", value=o["success_percent"] / 100, unit="0-1 gateway success rate over 30 days", source="APIMODELS reliability page",
                                   tier=T2, model_id=key, date=o["window_end"], method=f"successes / (successes + failures), {o['window_start']} to {o['window_end']}",
                                   rationale=LIMITS, kind="telemetry", url=URL)]
    return out
