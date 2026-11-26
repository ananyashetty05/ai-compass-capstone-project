"""Provider metadata adapter contract.

An adapter reports what a provider's OWN API returns, and says plainly which fields it cannot supply (``needs_manual``: official documentation or manual
verification is required; nothing is guessed). Adapters implement the catalogue engine's ``Source`` protocol, so discovered models flow through the existing
merge / lifecycle / provenance machinery and land in the existing ``catalog_*`` tables; registry-specific facts (capabilities, languages) are returned
separately and stored in ``registry_*`` by the sync service.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from app.services.catalog.sources import SourceResult
from app.services.catalog.state import AUTH_PROVIDER, Observation, SourceState


class AdapterError(Exception):
    """kind: not_configured | auth | rate_limited | network | malformed | upstream | no_public_api"""

    def __init__(self, kind: str, message: str = ""):
        super().__init__(message or kind)
        self.kind = kind


@dataclass
class ProviderModelInfo:
    model_id: str
    name: str
    context_window: Optional[int] = None
    max_output_tokens: Optional[int] = None
    input_modalities: Tuple[str, ...] = ()
    output_modalities: Tuple[str, ...] = ()
    capabilities: Dict[str, str] = field(default_factory=dict)          # vocabulary key -> supported | unsupported | unknown (only what the API states)
    languages: List[Tuple[str, str]] = field(default_factory=list)      # (language tag, scope)
    created_at: Optional[str] = None
    deprecated: bool = False
    expires_at: Optional[str] = None
    description: Optional[str] = None


@dataclass
class AdapterResult:
    provider: str
    models: List[ProviderModelInfo] = field(default_factory=list)
    rejected: int = 0


class ProviderAdapter:
    provider: str = ""                  # display name used as the offering provider (matches the catalogue's provider names)
    developer_slug: str = ""
    source_id: str = ""
    api_url: Optional[str] = None       # the public model-list endpoint, or None when the provider has none
    key_setting: Optional[str] = None   # NAME of the settings attribute holding the key (never the value)
    hosts: Tuple[str, ...] = ()
    # which fields the API supplies, and which require official documentation / manual verification
    api_fields: Tuple[str, ...] = ()
    needs_manual: Tuple[str, ...] = ()

    def __init__(self, client: Optional[httpx.Client] = None, key: Optional[str] = None):
        self._client = client
        self._key = key

    # -- to implement ---------------------------------------------------------
    def list_models(self) -> AdapterResult:
        raise NotImplementedError

    # -- shared -----------------------------------------------------------------
    def key(self) -> str:
        from app.core.config import settings
        k = self._key if self._key is not None else (getattr(settings, self.key_setting, "") if self.key_setting else "")
        if not k:
            raise AdapterError("not_configured", f"{self.key_setting} is not set")
        return k

    def http_get_json(self, url: str, headers: dict):
        host = httpx.URL(url).host
        if host not in self.hosts or httpx.URL(url).scheme != "https":
            raise AdapterError("upstream", "destination not allowed")
        own = self._client is None
        http = self._client or httpx.Client(follow_redirects=False, timeout=20.0)
        try:
            resp = http.get(url, headers=headers)
        except httpx.HTTPError:
            raise AdapterError("network", "provider unreachable") from None
        finally:
            if own:
                http.close()
        if resp.status_code == 401:
            raise AdapterError("auth", "provider rejected the credentials (401)")
        if resp.status_code == 403:
            raise AdapterError("forbidden", "provider denied access (403)")
        if resp.status_code == 429:
            raise AdapterError("rate_limited", "provider rate limit (429)")
        if resp.status_code >= 400:
            raise AdapterError("upstream", f"provider returned HTTP {resp.status_code}")
        try:
            return resp.json()
        except ValueError:
            raise AdapterError("malformed", "response is not JSON") from None

    def describe(self) -> dict:
        return {"provider": self.provider, "public_discovery_api": bool(self.api_url), "api_url": self.api_url, "api_fields": list(self.api_fields),
                "needs_manual_or_official_docs": list(self.needs_manual), "key_setting": self.key_setting}

    # -- catalogue engine integration (Source protocol) ----------------------------
    kind = "provider_api"
    default_interval_minutes = 720

    def observations(self, res: AdapterResult) -> List[Observation]:
        out = []
        for m in res.models:
            caps = tuple(sorted(k for k, v in m.capabilities.items() if v == "supported"))
            out.append(Observation(source_id=self.source_id, authority=AUTH_PROVIDER, offering_provider=self.provider, offering_model_id=m.model_id, name=m.name,
                                   developer=self.developer_slug or None, description=m.description, released_at=m.created_at, released_at_kind="unknown",
                                   context_window=m.context_window, max_output_tokens=m.max_output_tokens, input_modalities=m.input_modalities, output_modalities=m.output_modalities,
                                   capabilities=caps, expires_at=m.expires_at, deprecated=m.deprecated))
        return out

    def fetch(self, state: SourceState, developers: dict, now: datetime) -> SourceResult:
        res = self.list_models()
        # complete=False: this source never causes a model to be marked missing/unavailable; absence needs the existing multi-run confirmation, not a single list.
        return SourceResult(observations=self.observations(res), complete=False, raw_count=len(res.models) + res.rejected, rejected=res.rejected)
