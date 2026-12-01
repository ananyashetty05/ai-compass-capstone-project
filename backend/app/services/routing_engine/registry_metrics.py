"""Reference figures about a registry candidate, shown beside a decision. NOTHING here is ranking evidence.

Time to first token and output speed are not end-to-end latency and are never converted into it. A price per million tokens is not a cost per request;
per-request cost evidence is created only by ``model_intel.bridge.usage_cost_records`` from measured token counts.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def _day(value: Any) -> Optional[str]:
    return str(value)[:10] if value else None


def _source_text(row: Dict[str, Any]) -> str:
    return str(row.get("attribution") or row.get("source") or "unnamed source")


def route_price_references(offerings: List[Dict[str, Any]], endpoint_model_id: str, endpoint_provider: str) -> List[Dict[str, Any]]:
    """Published prices of OTHER routes to the same model. A price belongs to its route, so these are shown and never rank this endpoint."""
    out = []
    for o in offerings:
        i, out_price = o.get("input_per_million"), o.get("output_per_million")
        if (o.get("model_id") == endpoint_model_id and o.get("provider") == endpoint_provider) or not o.get("listed", True) or str(o.get("model_id")).endswith(":batch") or not i or not out_price:
            continue
        out.append({"metric": "route_price", "label": f"Price via {o['provider']}", "value": None, "unit": f"${i:g} input / ${out_price:g} output per million tokens",
                    "source": f"{o['provider']} price list ({str(o.get('authority') or 'unnamed').replace('_', ' ')})", "url": None, "date": o.get("price_verified_at"),
                    "note": "This is a different route's price, so it does not rank the endpoint recommended here."})
    return sorted(out, key=lambda r: r["label"])


def reference_price_references(prices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Model-level published unit prices, exactly as recorded."""
    out = []
    for p in prices:
        i, o = p.get("input_price"), p.get("output_price")
        if p.get("valid_to") or p.get("unit") != "per_million_tokens" or p.get("currency") != "USD" or i is None or o is None or (i == 0 and o == 0):
            continue
        out.append({"metric": "reference_price", "label": "Reference price", "value": None, "unit": f"${float(i):g} input / ${float(o):g} output per million tokens",
                    "source": _source_text(p), "url": p.get("url"), "date": _day(p.get("verified_at") or p.get("valid_from")),
                    "note": "A price per million tokens is not a cost per request. It ranks only once token counts have been measured for this model."})
    return out


def references(benchmarks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every recorded figure about a model, as a reference: value, unit, source and date, and why it does not rank by itself."""
    out = []
    for b in sorted(benchmarks, key=lambda b: str(b.get("metric"))):
        speed = b.get("metric") == "aa_output_tokens_per_second" or str(b.get("metric")).startswith("aa_time_to_")
        verified = b.get("scale_min") is not None and b.get("scale_max") is not None and bool(b.get("task_scopes"))
        note = ("The source's computed time for a standard request; shown, never used as end-to-end latency." if b.get("metric") == "aa_end_to_end_response_time" else
                "A speed measurement, not end-to-end response time; shown, never converted into latency." if speed else
                "Has a verified scale and task scope; ranks quality for those tasks when the evidence bridge is on." if verified else
                "No verified scale and task scope are recorded for this benchmark, so it does not rank quality.")
        out.append({"metric": b.get("metric"), "label": b.get("name") or str(b.get("metric")).replace("_", " "), "value": b.get("value"), "unit": b.get("unit"),
                    "source": _source_text(b), "url": b.get("url"), "date": _day(b.get("retrieved_at")), "note": note})
    return out
