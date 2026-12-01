"""ER-PCR policy: every tunable number in the decision engine lives here, with its meaning.

These are POLICY parameters (documented design choices), not statistics estimated from data. None of them is described to the user as a measurement.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

OBJECTIVES: Tuple[str, ...] = ("quality", "cost", "latency", "reliability", "risk")
FIT = "preference_alignment"                       # task fit: the registry/API name of the fit objective
ALL_OBJECTIVES: Tuple[str, ...] = (FIT, *OBJECTIVES)


@dataclass(frozen=True)
class ErPcrPolicy:
    # Weight of documented task fit when the user has also prioritised other objectives. With no stated priority, fit alone orders candidates.
    fit_share: float = 0.55
    # Objectives that always rank, besides fit, even when the user states no priority: quality (task success and instruction following), reliability
    # (operational success) and risk (safety). Amended 2026-12-02 on the project owner's instruction so that every approved metric counts in the score. Cost and
    # latency rank only when the user prioritises them. An empty tuple restores "fit alone unless prioritised".
    default_primary: Tuple[str, ...] = ("quality", "reliability", "risk")
    # Fixed normalization anchors (candidate-independent). Utility 1 at/below the best anchor, 0 at/above the worst, log-linear between, saturating outside.
    cost_usd_per_request: Tuple[float, float] = (1e-5, 1e-1)      # best, worst
    latency_seconds: Tuple[float, float] = (0.2, 60.0)            # best, worst
    # Freshness windows in days, per kind of evidence (pricing changes fastest; capability and privacy terms change slower).
    freshness_days: Tuple[Tuple[str, int], ...] = (("pricing", 90), ("benchmark", 180), ("telemetry", 30), ("capability", 365), ("privacy", 365), ("default", 365))
    # A winner counts as robust to re-weighting if it survives this share of the total weight moved in the least favourable direction.
    safe_weight_shift: float = 0.10
    # Score differences below this (display only) are described as "almost identical"; ordering is always exact.
    near_tie_margin: float = 0.005
    score_decimals: int = 12
    # Rival optimistic-bound rule: a leader is not verified when some other eligible candidate's best case U_j exceeds the leader's credited score
    # S by more than this. A numerical tolerance, deliberately separate from near_tie_margin (which is display-only).
    rival_upper_epsilon: float = 1e-12
    # The rival rule above uses U only to QUALIFY a decision (it never changes the order). The research paper describes U as a display and gap-finding
    # quantity and does not state this rule, so it is switchable: False gives the narrower reading of Section 3.5.3.
    rival_upper_bound_rule: bool = True
    # Ordinal utility of a documented consumer-product access class (approved ecosystem only). It is a policy ordering of access terms, not a price, and
    # is never compared with per-request USD costs: the two pools are never ranked together.
    access_class_utility: Tuple[Tuple[str, float], ...] = (("completely_free", 1.0), ("self_hosted_open_weight", 1.0), ("free_tier_limited", 0.75),
                                                           ("pay_as_you_go", 0.5), ("paid_subscription", 0.3))
    # Two equally strong, equally recent records for one metric whose utilities differ by more than this are conflicting: shown, never ranked.
    evidence_conflict_tolerance: float = 0.02
    # Largest absolute personal-feedback adjustment (same value as feedback_store.MAX_LEARNING_BONUS). Feedback only separates exactly equal scores.
    feedback_cap: float = 0.12

    def freshness_for(self, kind: str) -> int:
        d = dict(self.freshness_days)
        return d.get(kind, d["default"])


POLICY = ErPcrPolicy()


def validate_weights(weights: Dict[str, float]) -> Dict[str, float]:
    """Non-negative, finite, sums to 1. Raises ValueError otherwise (never silently repairs invalid input)."""
    import math
    if not weights:
        raise ValueError("weights must not be empty")
    for k, v in weights.items():
        if not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"weight {k!r} must be a finite number >= 0")
    s = math.fsum(weights.values())
    if s <= 0:
        raise ValueError("weights must not all be zero")
    return {k: v / s for k, v in weights.items()}
