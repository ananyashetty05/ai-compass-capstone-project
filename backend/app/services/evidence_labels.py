"""Plain statements about the evidence already in a routing decision: what kind of cost a value is, and whether a cell ranked this query.

Reads the engine's own output. It changes no value, tier or order.
"""
from __future__ import annotations

from typing import Any, Dict

COST_BASIS = {
    "access_class_v1": ("access_class", "Access-class utility", "An ordering of documented access terms (free, free tier, paid). It is not a price or an API cost."),
    "request_cost_v1": ("estimated_request_cost", "Estimated request cost", "The route's published token prices applied to estimated token counts for this query. Not a billed amount."),
    "measured_usage_cost_v1": ("estimated_from_measured_usage", "Estimated request cost from measured usage",
                               "Token counts measured on earlier requests to this model, at a reference price. Not a billed amount."),
}
NO_COST = ("none", "No request cost", "No request cost can be stated. Published token prices, where they exist, are listed separately and do not rank.")


def cost_basis(cell: Dict[str, Any]) -> Dict[str, str]:
    method = str(cell.get("method") or "")
    for prefix, (kind, label, text) in COST_BASIS.items():
        if method.startswith(prefix):
            return {"kind": kind, "label": label, "explanation": text}
    if cell.get("utility") is not None or cell.get("raw_value") is not None:
        return {"kind": "evidence_record", "label": "Recorded request cost", "explanation": str(cell.get("note") or "From an evidence record; see its source and method.")}
    return {"kind": NO_COST[0], "label": NO_COST[1], "explanation": NO_COST[2]}


def use_state(cell: Dict[str, Any]) -> Dict[str, str]:
    """ranks | rankable | display_only | unknown, with the demotion made explicit."""
    stale = cell.get("freshness") == "stale"
    if cell.get("utility") is not None:
        state, label = ("ranks", "Ranks this query") if cell.get("used_in_ranking") else ("rankable", "Rankable, not prioritised")
    elif cell.get("raw_value") is not None or cell.get("status") == "conflicting":
        state, label = "display_only", "Shown only, cannot rank"
    else:
        state, label = "unknown", "Unknown"
    if stale:
        label += " · out of date, demoted one evidence level"
    return {"state": state, "label": label}


def annotate(engine: Dict[str, Any]) -> Dict[str, Any]:
    for candidate in engine.get("candidates") or []:
        for objective, cell in (candidate.get("evidence") or {}).items():
            cell["use"] = use_state(cell)
            if objective == "cost":
                cell["basis"] = cost_basis(cell)
    return engine
