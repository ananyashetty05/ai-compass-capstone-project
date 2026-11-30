"""What AI Compass actually holds about one model, with the basis of every capability. Resolution order: approved product list, verified registry record,
catalogue record, built-in application list. Unknown stays unknown: nothing is filled in from the model's name."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from app.core.logging import get_logger
from app.schemas.model import ModelMetadata
from app.services.tutorial import knowledge as K

logger = get_logger(__name__)
DOCUMENTED, POSITIONING, LISTED = "provider_documented", "vendor_positioning", "catalogue_listed"
BASIS_TEXT = {DOCUMENTED: "Provider documentation", POSITIONING: "Vendor's published positioning (curated, not tested)", LISTED: "Catalogue listing (not verified against provider documentation)"}
PRICING = {"completely_free": "Listed as free", "free_tier_limited": "Free tier with limits is documented", "pay_as_you_go": "Pay-as-you-go",
           "paid_subscription": "Paid subscription", "self_hosted_open_weight": "Open weights you can run yourself (you pay for hardware)"}


@dataclass
class Capability:
    family: str
    basis: str
    evidence_url: Optional[str] = None
    input_languages: List[str] = field(default_factory=list)
    output_languages: List[str] = field(default_factory=list)
    pivot_language: Optional[str] = None


@dataclass
class ModelFacts:
    model_id: str
    name: str
    provider: str
    access: str                                  # app | platform | api (an API is recorded) | weights (open weights, no hosted API recorded) | unknown
    record: str                                  # approved_product | registry | catalogue | application
    developer: Optional[str] = None
    family: Optional[str] = None
    category: Optional[str] = None
    product_kind: Optional[str] = None
    description: Optional[str] = None
    description_basis: Optional[str] = None
    url: Optional[str] = None
    url_label: str = "Official page"
    requires_account: bool = False
    capabilities: List[Capability] = field(default_factory=list)
    unrecognised_tags: List[str] = field(default_factory=list)
    input_types: List[str] = field(default_factory=list)
    input_types_basis: Optional[str] = None
    context_window: Optional[int] = None
    pricing: Optional[str] = None
    open_weights: bool = False
    retired: bool = False
    deprecated: bool = False
    retires_at: Optional[str] = None
    lifecycle_note: Optional[str] = None
    endpoint_id: Optional[str] = None
    output_type: Optional[str] = None            # image | video | audio when the catalogue lists that output; text is not assumed
    sources: List[Dict[str, str]] = field(default_factory=list)

    def families(self) -> List[str]:
        return list(dict.fromkeys(c.family for c in self.capabilities))

    def has(self, *families: str) -> bool:
        return any(f in self.families() for f in families)


def safe_url(url: Optional[str]) -> Optional[str]:
    """Only a plain https URL without credentials is ever returned as a link."""
    if not isinstance(url, str) or len(url) > 500:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or any(ch.isspace() for ch in url.strip()):
        return None
    return url.strip()


def clean_text(text: Optional[str], limit: int = 400) -> Optional[str]:
    """Third-party description text, reduced to plain prose (it is only ever rendered as text)."""
    if not text:
        return None
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text))
    t = re.sub(r"<[^>]*>|[`*_#|]+", " ", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0] + "…"
    return t or None


def _add_source(f: ModelFacts, label: str, url: Optional[str]) -> None:
    u = safe_url(url)
    if u and all(s["url"] != u for s in f.sources):
        f.sources.append({"label": label, "url": u})


def _tag_capabilities(f: ModelFacts, tags: List[str], basis: str) -> None:
    for tag in tags:
        fam = K.family_for(tag, f.category)
        if fam is None:
            f.unrecognised_tags.append(tag.replace("-", " ").replace("_", " "))
        elif fam not in f.families():
            f.capabilities.append(Capability(fam, basis))


def _lifecycle(f: ModelFacts, m: ModelMetadata) -> None:
    f.retired = m.lifecycle_status == "retired"
    f.deprecated = m.lifecycle_status == "deprecated"
    f.retires_at = m.retires_at
    if f.retired or f.deprecated:
        reason, _, source = (m.lifecycle_reason or "").partition("Source:")
        f.lifecycle_note = clean_text(reason, 300)
        _add_source(f, "Provider's retirement notice", source.strip())


def from_approved(m: ModelMetadata) -> ModelFacts:
    platform = m.entry_type == "inference_model"
    f = ModelFacts(m.model_id, m.model_name, m.provider, "platform" if platform else "app", "approved_product", developer=m.developer, category=m.ecosystem_category,
                   product_kind=m.product_kind, description=clean_text(m.description), description_basis="AI Compass product list, written from the vendor's positioning",
                   url=safe_url(m.external_url), url_label=f"Open {m.model_name}", requires_account=m.authentication_requirement == "account",
                   pricing=PRICING.get(m.pricing_category), open_weights=m.weights_status == "open_weights")
    _tag_capabilities(f, list(m.strengths or []), POSITIONING)
    _lifecycle(f, m)
    _add_source(f, "Official product page", m.external_url)
    return f


def from_catalogue(m: ModelMetadata, record: str = "catalogue") -> ModelFacts:
    # An API is claimed only where the record says there is one; a repository of open weights is not an API.
    if m.entry_type != "inference_model":
        access = "app"
    elif m.api_available is True:
        access = "api"
    else:
        access = "weights" if m.weights_status == "open_weights" else "unknown"
    api = access == "api"
    cat = m.catalog or {}
    f = ModelFacts(m.model_id, m.model_name, m.provider, access, record, developer=m.developer, family=m.model_family,
                   description=clean_text(m.description), description_basis="Catalogue description (reported by a third party or the developer's repository)",
                   url=safe_url(m.external_url), url_label="Model page" if access == "weights" else "Provider documentation", requires_account=False,
                   output_type=m.modality if m.modality in {"image", "video", "audio"} else None,
                   context_window=m.context_window if m.context_window and m.context_window > 0 else None,
                   pricing=PRICING.get(m.pricing_category), open_weights=m.weights_status == "open_weights", endpoint_id=m.model_id if api else None)
    _tag_capabilities(f, list(m.capabilities or []), LISTED)
    inputs = [x for x in (m.modalities or []) if x in {"text", "image", "audio", "video", "file"}]
    if inputs:
        f.input_types, f.input_types_basis = inputs, LISTED
    _lifecycle(f, m)
    for d in cat.get("destinations", [])[:3]:
        _add_source(f, d.get("label") or "Provider page", d.get("url"))
    _add_source(f, "Provider page", m.external_url)
    return f


def from_registry(view: ModelMetadata, caps: dict, endpoint_id: str, provider: str) -> ModelFacts:
    from app.services.model_intel import capability_registry as CR
    f = from_catalogue(view, "registry")
    f.model_id = f.endpoint_id = endpoint_id
    f.provider, f.access = provider, "api"
    f.capabilities, f.unrecognised_tags = [], []
    verified_inputs: set = set()
    urls: List[str] = []
    for key, rec in sorted(caps.items()):
        if rec["status"] != "supported" or rec["verification"] not in CR.VERIFIED:
            continue                                        # unverified third-party flags are never presented as capabilities of a verified variant
        fam = K.family_for(key)
        if fam is None or fam in f.families():
            continue
        url = safe_url(next((e.get("url") for e in rec["evidence"] if e.get("url") and e.get("status") == "supported"), None))
        f.capabilities.append(Capability(fam, DOCUMENTED, url, sorted(rec["languages"].get("input", {})), sorted(rec["languages"].get("output", {})), rec.get("pivot_language")))
        verified_inputs |= set(rec["input_modalities"])
        if url:
            urls.append(url)
    if verified_inputs:
        f.input_types, f.input_types_basis = sorted(verified_inputs), DOCUMENTED
    if urls:
        f.url, f.url_label = urls[0], "Provider documentation"
        # a catalogue description is third-party text; keep it only with its label
        for u in dict.fromkeys(urls):
            _add_source(f, "Provider documentation (evidence)", u)
    return f


def _matches(model_id: str, provider: Optional[str], offering_id: str, offering_provider: str) -> bool:
    if provider and offering_provider.lower() != provider.lower():
        return False
    return model_id in (offering_id, f"{offering_provider.lower()}/{offering_id}")


def resolve(model_id: str, provider: Optional[str] = None) -> Optional[ModelFacts]:
    """None when AI Compass holds no record for this id. A failing data source is skipped, never guessed around."""
    if model_id.startswith("eco/"):
        from app.data.approved_ecosystem import approved_models
        m = next((x for x in approved_models() if x.model_id == model_id), None)
        return from_approved(m) if m else None
    try:
        from app.services.routing_engine import registry_discovery as RD
        snap = RD.snapshot()
        for key, caps in snap.capabilities.items():
            view = snap.models.get(key)
            if view is None:
                continue
            for o in (view.catalog or {}).get("offerings", []):
                if _matches(model_id, provider, o["model_id"], o["provider"]):
                    facts = from_registry(view, caps, o["model_id"], o["provider"])
                    if facts.capabilities:
                        return facts
    except Exception as exc:
        logger.info("tutorial: registry record unavailable (%s)", type(exc).__name__)
    try:
        from app.services.catalog import registry as catalog_registry
        m = catalog_registry.find(model_id, provider) or catalog_registry.find(model_id)
        if m and (not provider or m.provider.lower() == provider.lower() or any(o["provider"].lower() == provider.lower() for o in (m.catalog or {}).get("offerings", []))):
            return from_catalogue(m)
    except Exception as exc:
        logger.info("tutorial: catalogue record unavailable (%s)", type(exc).__name__)
    try:
        from app.services.model_registry import _AI_APPLICATIONS, api_models
        for m in [*_AI_APPLICATIONS, *api_models()]:
            if m.model_id == model_id and (not provider or m.provider.lower() == provider.lower()):
                return from_catalogue(m, "application")
    except Exception as exc:
        logger.info("tutorial: static record unavailable (%s)", type(exc).__name__)
    return None
