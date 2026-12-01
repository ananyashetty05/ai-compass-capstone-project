"""The fallbacks of ONE routing decision, read from that decision's own ranking. No model, developer or provider has a standing position anywhere.

This only describes the ranking ER-PCR already produced. Candidates with equal evidence share a position; the order in which equals are listed comes from
the paper's deterministic tie-break and is stated to be exactly that, never a preference.
"""
from __future__ import annotations

from typing import Any, Dict, List

LIMIT = 5
OBJECTIVE = {"preference_alignment": "task fit", "quality": "quality", "cost": "cost", "latency": "latency", "reliability": "reliability", "risk": "risk"}


def _level(row: Any) -> tuple:
    return (round(row.robust_score, 12), round(row.learning_adjustment, 12))       # evidence score, then the user's own feedback


def positions(rows: List[Any]) -> Dict[str, Dict[str, Any]]:
    """model_id -> the position this decision supports. Candidates with equal evidence (and equal feedback) share one; the listing order among them is
    not a rank and must not be shown as one."""
    out = {}
    for r in rows:
        out[r.model_id] = {"position": 1 + sum(1 for x in rows if _level(x) > _level(r)), "tied": sum(1 for x in rows if _level(x) == _level(r)) > 1}
    return out


def build(rows: List[Any], selection: Any, limit: int = LIMIT) -> Dict[str, Any]:
    chosen_id = getattr(selection, "selected_model_id", None)
    chosen = next((r for r in rows if r.model_id == chosen_id), None)
    if chosen is None:
        return {"basis": "This routing decision", "decision_status": getattr(selection, "decision_status", None), "items": [],
                "note": "No eligible candidate, so this decision has no fallback."}
    others = [r for r in rows if r.model_id != chosen_id]
    items = []
    for r in others[:limit]:
        tied_with_selected = _level(r) == _level(chosen)
        group = [x for x in others if _level(x) == _level(r)]
        position = 1 + sum(1 for x in others if _level(x) > _level(r))
        ranked = [OBJECTIVE.get(d, d) for d in r.score_weights if d not in r.evidence_gaps]
        if tied_with_selected:
            reason = "Equal to the selected model on everything that ranks this query. Either is an equally supported choice."
        else:
            reason = f"Evidence-supported score {r.robust_score:.3f} against the selected model's {chosen.robust_score:.3f}, counting {', '.join(ranked) or 'no verified objective'}."
        if r.evidence_gaps:
            reason += " Not verified for it: " + ", ".join(OBJECTIVE.get(d, d) for d in r.evidence_gaps) + "."
        items.append({"model_id": r.model_id, "model_name": r.model_name, "provider": r.provider, "position": position, "tied": len(group) > 1 or tied_with_selected,
                      "tied_with_selected": tied_with_selected, "score": r.robust_score, "gap_to_selected": round(chosen.robust_score - r.robust_score, 12),
                      "executable": bool(r.executable), "evidence_gaps": list(r.evidence_gaps), "reason": reason})
    note = ("Taken from this query's ranking only; another query, different priorities or new evidence can give a different list. Equal candidates share a "
            "position. Where equals are listed one after another, the order follows a fixed tie rule (your feedback, preferred provider, known cost, list order, "
            "identifier) and says nothing about which is better.")
    return {"basis": "This routing decision", "decision_status": getattr(selection, "decision_status", None), "items": items, "note": note}
