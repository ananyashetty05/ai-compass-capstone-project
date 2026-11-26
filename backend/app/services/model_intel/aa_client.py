"""Artificial Analysis (AA) Free API client.

Endpoint (official OpenAPI): GET https://artificialanalysis.ai/api/v2/language/models/free   header ``x-api-key``.
Documented behaviour this client relies on (artificialanalysis.ai/data-api/docs): envelope ``{tier, data, pagination}``; list pagination via ``page``;
401 missing/invalid key; 403 tier does not cover the endpoint; 429 daily quota exhausted with ``Retry-After``; 500 transient; a null value means
"not measured", never zero; rate-limit headers ``X-RateLimit-Limit/Remaining/Reset``; Free tier = 100 requests per fixed 24 h window.

Safety: the key is read from settings only, is never logged or put into an exception, and ``repr`` is redacted. Only the AA host is contacted.
Attribution is mandatory on all tiers and is attached to every result.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import httpx

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

AA_HOST = "artificialanalysis.ai"
AA_FREE_URL = f"https://{AA_HOST}/api/v2/language/models/free"
ATTRIBUTION = "Model benchmark and price data: Artificial Analysis (https://artificialanalysis.ai)"
MAX_PAGES = 20                    # hard stop: the Free quota is 100 requests per 24 h
MAX_BYTES = 8 * 1024 * 1024
MAX_RETRY_AFTER_SECONDS = 60.0    # a longer 429 wait is reported to the caller, never slept through
TRANSIENT = {500, 502, 503, 504}


class AAError(Exception):
    """Classified, safe-to-display failure. Never contains the key or an upstream body."""

    def __init__(self, kind: str, message: str = "", *, retry_after: Optional[float] = None, status: Optional[int] = None):
        super().__init__(message or kind)
        self.kind = kind                     # not_configured | auth | forbidden | rate_limited | transient | network | malformed | blocked
        self.retry_after = retry_after
        self.status = status


@dataclass
class RateLimit:
    limit: Optional[int] = None
    remaining: Optional[int] = None
    reset: Optional[str] = None


@dataclass
class AAResult:
    models: list = field(default_factory=list)       # validated model rows (dicts, AA field names preserved)
    rejected: int = 0
    tier: Optional[str] = None
    intelligence_index_version: Any = None
    pages: int = 0
    requests_made: int = 0
    rate_limit: RateLimit = field(default_factory=RateLimit)
    content_hash: str = ""
    attribution: str = ATTRIBUTION
    from_cache: bool = False
    complete: bool = True                            # False when the page budget ended while has_more was still true


def _int(v: Any) -> Optional[int]:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _rate_limit(headers: Any) -> RateLimit:
    return RateLimit(_int(headers.get("X-RateLimit-Limit")), _int(headers.get("X-RateLimit-Remaining")), headers.get("X-RateLimit-Reset"))


def validate_row(row: Any) -> bool:
    """A usable model row has a string id, a name and a creator object with an id. Anything else is rejected, never repaired."""
    if not isinstance(row, dict):
        return False
    cr = row.get("model_creator")
    return (isinstance(row.get("id"), str) and bool(row["id"]) and isinstance(row.get("name"), str) and bool(row["name"])
            and isinstance(cr, dict) and isinstance(cr.get("id"), str) and bool(cr["id"]))


_cache: dict = {"at": None, "result": None}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.update(at=None, result=None)


class ArtificialAnalysisClient:
    def __init__(self, api_key: Optional[str] = None, *, client: Optional[httpx.Client] = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, max_retries: int = 3, base_delay: float = 1.0, url: str = AA_FREE_URL):
        self._key = (api_key if api_key is not None else settings.ARTIFICIAL_ANALYSIS_API_KEY) or ""
        self._client = client
        self._sleep, self._clock = sleep, clock
        self._max_retries, self._base_delay, self._url = max_retries, base_delay, url
        if httpx.URL(url).host != AA_HOST or httpx.URL(url).scheme != "https":
            raise AAError("blocked", "only https://artificialanalysis.ai may be contacted")

    def __repr__(self) -> str:
        return f"ArtificialAnalysisClient(configured={bool(self._key)})"

    @property
    def configured(self) -> bool:
        return bool(self._key.strip())

    def _get(self, http: httpx.Client, params: dict) -> httpx.Response:
        """One request with retry on transient failure and a bounded wait on 429. Raises AAError."""
        attempt = 0
        waited_429 = False
        while True:
            try:
                resp = http.get(self._url, params=params, headers={"x-api-key": self._key, "Accept": "application/json"}, timeout=20.0)
            except httpx.TimeoutException:
                kind = "network"
                resp = None
            except httpx.TransportError:
                kind = "network"
                resp = None
            if resp is not None:
                code = resp.status_code
                if 300 <= code < 400:
                    raise AAError("blocked", "unexpected redirect", status=code)       # redirects are never followed
                if code == 401:
                    raise AAError("auth", "Artificial Analysis rejected the API key (401)", status=401)
                if code == 403:
                    raise AAError("forbidden", "the key's tier does not cover this endpoint (403)", status=403)
                if code == 429:
                    ra = None
                    try:
                        ra = float(resp.headers.get("Retry-After"))
                    except (TypeError, ValueError):
                        ra = None
                    if ra is not None and ra <= MAX_RETRY_AFTER_SECONDS and not waited_429:
                        waited_429 = True
                        self._sleep(ra)
                        continue
                    raise AAError("rate_limited", "Artificial Analysis rate limit reached (429)", retry_after=ra, status=429)
                if code in TRANSIENT:
                    kind = "transient"
                elif 200 <= code < 300:
                    return resp
                else:
                    raise AAError("malformed", f"unexpected HTTP status {code}", status=code)
            if attempt >= self._max_retries:
                raise AAError(kind, "Artificial Analysis is temporarily unavailable")
            self._sleep(self._base_delay * (2 ** attempt))
            attempt += 1

    def fetch_free_models(self, *, use_cache: bool = True, max_pages: int = MAX_PAGES) -> AAResult:
        if not self.configured:
            raise AAError("not_configured", "ARTIFICIAL_ANALYSIS_API_KEY is not set")
        ttl = float(settings.AA_CACHE_SECONDS)
        with _cache_lock:
            if use_cache and _cache["result"] is not None and _cache["at"] is not None and self._clock() - _cache["at"] < ttl:
                cached: AAResult = _cache["result"]
                return AAResult(**{**cached.__dict__, "from_cache": True})
        own = self._client is None
        http = self._client or httpx.Client(follow_redirects=False)
        out = AAResult()
        seen: set = set()
        try:
            page = 1
            while True:
                resp = self._get(http, {"page": page} if page > 1 else {})
                out.requests_made += 1
                if len(resp.content) > MAX_BYTES:
                    raise AAError("malformed", "response too large")
                try:
                    body = resp.json()
                except (ValueError, json.JSONDecodeError):
                    raise AAError("malformed", "response is not JSON") from None
                if not isinstance(body, dict) or not isinstance(body.get("data"), list):
                    raise AAError("malformed", "unexpected response envelope")
                out.tier = body.get("tier") or resp.headers.get("X-AA-Tier") or out.tier
                out.intelligence_index_version = body.get("intelligence_index_version", out.intelligence_index_version)
                out.rate_limit = _rate_limit(resp.headers)
                out.pages += 1
                for row in body["data"]:
                    if validate_row(row) and row["id"] not in seen:
                        seen.add(row["id"])
                        out.models.append(row)
                    else:
                        out.rejected += 1
                pg = body.get("pagination")
                has_more = bool(isinstance(pg, dict) and pg.get("has_more"))
                if not has_more:
                    break
                if page >= max_pages or (out.rate_limit.remaining is not None and out.rate_limit.remaining <= 1):
                    out.complete = False                   # stop before exhausting the daily quota; the caller is told the list is partial
                    break
                page += 1
        finally:
            if own:
                http.close()
        out.content_hash = hashlib.sha256(json.dumps(out.models, sort_keys=True, default=str).encode()).hexdigest()
        if out.complete:
            with _cache_lock:
                _cache.update(at=self._clock(), result=out)
        return out
