"""Per-listing source observations: build them from what a source returned, and nothing else.

An observation keeps the source's own identifier, values and units, next to the identity decision the matcher made about it. It is registry data for
discovery and inspection; it is not ranking evidence by itself.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from app.services.model_intel import normalize as N

AA_ROW_FIELDS = ("slug", "release_date", "openrouter_api_id", "evaluations", "pricing", "performance_v3", "performance", "artificial_analysis_intelligence_index_cost")
AA_UNITS = {"pricing": "USD per million tokens", "mean_output_tokens_per_second": "tokens per second", "mean_time_to_first_token_seconds": "seconds",
            "mean_time_to_first_answer_token_seconds": "seconds"}


def _hash(payload: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _row(source: str, external_id: str, key: Optional[str], status: str, basis: Optional[str], name: str, developer: Optional[str], observation: Dict[str, Any]) -> Dict[str, Any]:
    return {"source_id": source, "external_id": external_id, "canonical_key": key, "match_status": status, "match_basis": basis, "name": name[:300],
            "developer": developer, "observation": observation, "content_hash": _hash(observation)}


def from_artificial_analysis(raw_rows: List[Dict[str, Any]], matches: Dict[str, N.Match], family: Dict[str, N.FamilyPrice], index_version: Any = None) -> List[Dict[str, Any]]:
    """Every listed model, matched or not. Only fields the API returned are kept; a null stays null."""
    by_variant = {name: key for key, fam in family.items() for name in fam.variants}
    out = []
    for r in raw_rows:
        creator = r.get("model_creator") or {}
        observation = {k: r[k] for k in AA_ROW_FIELDS if r.get(k) is not None}
        observation["units"] = AA_UNITS
        if index_version not in (None, ""):
            observation["intelligence_index_version"] = index_version
        name = str(r.get("name") or "").strip()
        m = matches.get(r["id"]) or N.Match("candidate")
        if m.canonical_key:
            status, key, basis = "matched", m.canonical_key, m.basis
        elif name in by_variant:
            status, key, basis = "family_price", by_variant[name], N.FAMILY_PRICE_BASIS
        else:
            status, key, basis = ("ambiguous" if str(m.basis or "").startswith("ambiguous") else "unmatched"), None, m.basis
        out.append(_row(N.SOURCE_ID, r["id"], key, status, basis, name, creator.get("name"), observation))
    return out


def from_openrouter(state: Any) -> List[Dict[str, Any]]:
    """Listed OpenRouter offerings in the catalogue that carry the source's own values. Each route (including :batch and :free) is its own listing."""
    out = []
    for off in state.offerings.values():
        if off.source_id != "openrouter" or not off.listed or not off.facts:
            continue
        model = state.models.get(off.canonical_key)
        if model is None:
            continue
        observation = {**off.facts, "normalised_pricing": off.pricing, "normalised_unit": "USD per million tokens"}
        out.append(_row("openrouter", off.offering_model_id, off.canonical_key, "matched", "catalogue identity rules (exact offering id)",
                        off.facts.get("name") or model.name, model.developer, observation))
    source = state.sources.get("openrouter")
    for item in (getattr(source, "unlinked", None) or []):
        observation = {k: v for k, v in item.items() if v not in (None, [], {})}
        out.append(_row("openrouter", item["model_id"], None, "unmatched", f"namespace '{item['namespace']}' is not a registered developer; a developer is added only with official evidence",
                        item["name"], item["namespace"], observation))
    return out
