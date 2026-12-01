"""Official product facts (app/data/product_facts.json): what each approved product's own pages state, each with the exact quoted text and its URL.

Two facts are ER-PCR INPUTS, read through fields the router already has, with no change to its rules: the access class (cost objective, ``access_class_v1``)
and documented restricted data handling (risk objective and the strict-privacy filter). Both carry the date they were read, so the router's own freshness
windows apply. Everything else (plan prices, limits, policies) is shown to the user; ER-PCR has no input that takes it.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

PATH = Path(__file__).with_name("product_facts.json")
ACCESS_CLASSES = {"completely_free", "free_tier_limited", "pay_as_you_go", "paid_subscription", "self_hosted_open_weight"}


@lru_cache(maxsize=1)
def load() -> Dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


def for_product(model_id: str) -> Dict[str, Any]:
    """The facts for one approved product id ("eco/<slug>"), with the date they were read. Empty for anything else."""
    data = load()
    found = data["products"].get(model_id.removeprefix("eco/")) if model_id.startswith("eco/") else None
    return {**found, "retrieved": data["retrieved"]} if found else {}


def router_inputs(slug: str) -> Dict[str, Any]:
    """Only values backed by a quote and a URL. Nothing is returned for an unverified field, so the curated value stands, undated."""
    data = load()
    entry, out = data["products"].get(slug) or {}, {"dates": {}}
    access, handling = entry.get("access_class"), entry.get("data_handling")
    if access and access.get("value") in ACCESS_CLASSES and access.get("quote") and access.get("url"):
        out.update(pricing_category=access["value"], source_url=access["url"])
        out["dates"]["pricing"] = data["retrieved"]
    if handling and handling.get("value") == "provider_documented_restricted" and handling.get("quote") and handling.get("url"):
        out["data_handling_status"] = handling["value"]
        out["dates"]["privacy"] = data["retrieved"]
    return out
