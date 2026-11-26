"""Concrete adapters. Each states what its API supplies; everything else is ``needs_manual`` and stays unknown.

OpenAI        GET https://api.openai.com/v1/models                (Bearer)           -> id, created, owned_by only. No price/context/capabilities.
Anthropic     Models list via the official SDK (existing helper)                       -> id, display_name, max_input_tokens, deprecation fields.
Google Gemini models.list via the official SDK (existing helper)                       -> name, display_name, input_token_limit, supported_actions.
ElevenLabs    GET https://api.elevenlabs.io/v1/models            (xi-api-key)        -> model_id, name, languages, can_do_text_to_speech, max text length. No prices.
Sarvam AI     GET https://api.sarvam.ai/v2/models                (api-subscription-key) -> chat model ids only. Languages and INR prices are documented on docs.sarvam.ai, not in the API.
Sources: provider API reference pages (verified 2026-11-26 for ElevenLabs and Sarvam; OpenAI/Anthropic/Google as already used by services/provider_discovery.py).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, List, Optional

from app.core.config import settings
from app.services.model_intel.adapters.base import AdapterError, AdapterResult, ProviderAdapter, ProviderModelInfo


def _pos_int(v: Any) -> Optional[int]:
    try:
        n = int(v)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def _iso_from_epoch(v: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(float(v), tz=timezone.utc).isoformat() if v else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class OpenAIAdapter(ProviderAdapter):
    provider, developer_slug, source_id = "OpenAI", "openai", "openai_models_api"
    api_url, key_setting, hosts = "https://api.openai.com/v1/models", "OPENAI_API_KEY", ("api.openai.com",)
    api_fields = ("model_id", "created_at")
    needs_manual = ("context_window", "max_output_tokens", "pricing", "capabilities", "languages", "modalities", "lifecycle/deprecation")

    def list_models(self) -> AdapterResult:
        body = self.http_get_json(self.api_url, {"Authorization": f"Bearer {self.key()}"})
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise AdapterError("malformed", "unexpected model list shape")
        res = AdapterResult(self.provider)
        for r in rows:
            if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]:
                res.models.append(ProviderModelInfo(r["id"], r["id"], created_at=_iso_from_epoch(r.get("created"))))
            else:
                res.rejected += 1
        return res


class AnthropicAdapter(ProviderAdapter):
    provider, developer_slug, source_id = "Anthropic", "anthropic", "anthropic_models_api"
    api_url, key_setting = "SDK:anthropic.Models.list", "ANTHROPIC_API_KEY"
    api_fields = ("model_id", "display_name", "max_input_tokens", "deprecation/retirement dates (when present)")
    needs_manual = ("pricing", "capabilities", "languages", "modalities")

    def __init__(self, client=None, key=None, lister: Optional[Callable[[], list]] = None):
        super().__init__(client, key)
        self._lister = lister

    def list_models(self) -> AdapterResult:
        self.key()
        if self._lister is not None:
            rows = self._lister()
        else:
            from app.services import provider_discovery as pd
            try:
                rows = pd._anthropic_list_raw()
            except Exception as exc:                                  # classified, no upstream text
                raise AdapterError(pd.classify_exception(exc).kind) from None
        res = AdapterResult(self.provider)
        for r in rows:
            if not (isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]):
                res.rejected += 1
                continue
            life = r.get("lifecycle")
            res.models.append(ProviderModelInfo(r["id"], r.get("display_name") or r["id"], context_window=_pos_int(r.get("max_input_tokens")),
                                                deprecated=life in ("deprecated", "retired"), expires_at=r.get("retires_at") if isinstance(r.get("retires_at"), str) else None))
        return res


class GoogleAdapter(ProviderAdapter):
    provider, developer_slug, source_id = "Google", "google", "google_models_api"
    api_url, key_setting = "SDK:google-genai models.list", "GEMINI_API_KEY"
    api_fields = ("model_id", "display_name", "input_token_limit", "supported_actions (embedding only)")
    needs_manual = ("pricing", "most capabilities", "languages", "modalities", "lifecycle/deprecation")

    def __init__(self, client=None, key=None, lister: Optional[Callable[[], list]] = None):
        super().__init__(client, key)
        self._lister = lister

    def list_models(self) -> AdapterResult:
        self.key()
        if self._lister is not None:
            rows = self._lister()
        else:
            from app.services import provider_discovery as pd
            try:
                rows = pd._gemini_list_raw()
            except Exception as exc:
                raise AdapterError(pd.classify_exception(exc).kind) from None
        res = AdapterResult(self.provider)
        for r in rows:
            name = r.get("name") if isinstance(r, dict) else None
            if not isinstance(name, str) or not name:
                res.rejected += 1
                continue
            mid = name.split("/", 1)[1] if name.startswith("models/") else name
            actions = [a for a in (r.get("supported_actions") or []) if isinstance(a, str)]
            caps = {"embedding": "supported"} if "embedContent" in actions else {}     # the only action whose meaning is unambiguous
            res.models.append(ProviderModelInfo(mid, r.get("display_name") or mid, context_window=_pos_int(r.get("input_token_limit")), capabilities=caps,
                                                description=r.get("description") if isinstance(r.get("description"), str) else None))
        return res


class ElevenLabsAdapter(ProviderAdapter):
    provider, developer_slug, source_id = "ElevenLabs", "elevenlabs", "elevenlabs_models_api"
    api_url, key_setting, hosts = "https://api.elevenlabs.io/v1/models", "ELEVENLABS_API_KEY", ("api.elevenlabs.io",)
    api_fields = ("model_id", "name", "description", "languages", "can_do_text_to_speech", "maximum_text_length_per_request (characters)")
    needs_manual = ("pricing (API returns only cost factors)", "context window in tokens (not applicable: limit is in characters)", "speech-to-text models")

    def list_models(self) -> AdapterResult:
        body = self.http_get_json(self.api_url, {"xi-api-key": self.key()})
        if not isinstance(body, list):
            raise AdapterError("malformed", "unexpected model list shape")
        res = AdapterResult(self.provider)
        for r in body:
            if not (isinstance(r, dict) and isinstance(r.get("model_id"), str) and r["model_id"]):
                res.rejected += 1
                continue
            langs = [(l["language_id"], "speech_output") for l in (r.get("languages") or []) if isinstance(l, dict) and isinstance(l.get("language_id"), str) and l["language_id"]]
            tts = r.get("can_do_text_to_speech")
            caps = {"text-to-speech": "supported" if tts is True else ("unsupported" if tts is False else "unknown")}
            info = ProviderModelInfo(r["model_id"], r.get("name") or r["model_id"], capabilities=caps, languages=langs,
                                     description=r.get("description") if isinstance(r.get("description"), str) else None)
            if tts is True:
                info.input_modalities, info.output_modalities = ("text",), ("audio",)
            res.models.append(info)
        return res


class SarvamAdapter(ProviderAdapter):
    provider, developer_slug, source_id = "Sarvam AI", "sarvam", "sarvam_models_api"
    api_url, key_setting, hosts = "https://api.sarvam.ai/v2/models", "SARVAM_API_KEY", ("api.sarvam.ai",)
    api_fields = ("model_id (chat completion models only)",)
    needs_manual = ("languages (documented on docs.sarvam.ai per model)", "pricing (INR, documented, changes by date)", "context window", "capabilities", "speech/translation/vision models (not in the list endpoint)")

    def list_models(self) -> AdapterResult:
        body = self.http_get_json(self.api_url, {"api-subscription-key": self.key()})
        rows = body.get("data") if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise AdapterError("malformed", "unexpected model list shape")
        res = AdapterResult(self.provider)
        for r in rows:
            if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]:
                res.models.append(ProviderModelInfo(r["id"], r["id"]))
            else:
                res.rejected += 1
        return res


ALL_ADAPTERS = (OpenAIAdapter, GoogleAdapter, AnthropicAdapter, ElevenLabsAdapter, SarvamAdapter)
