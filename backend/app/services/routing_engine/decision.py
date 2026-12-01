"""ER-PCR decision mathematics (pure functions, no I/O).

Objectives J = {fit, quality, cost, latency, reliability, risk}; every utility is in [0,1], HIGHER = BETTER.

Which objectives rank candidates (the "primary set" P):
    fit is always primary. Amended 2026-12-02 (project owner's instruction): quality, reliability and risk are also always primary
    (policy.default_primary), so task success, instruction following, operational success and safety count in every score; capability support and context
    window count through fit and eligibility. A further objective d (cost, latency, or a re-weighted one) is primary iff the USER prioritised it: its explicit
    weight exceeds the system default, or an explicit adjustment raised it. Query-inferred multipliers and the old quality floor never enter the ranking.
    An unknown is not credited, so a candidate with less evidence scores lower and its gaps are reported; the equations below are unchanged.

Weights over P (sum 1):
    P empty            : w_fit = 1   (only when policy.default_primary is empty)
    P non-empty        : w_fit = f (policy fit_share); w_d = (1 - f) * e_d / sum_{k in P} e_k,   e_d = explicit weight of d

Score of candidate i (credit only for evidence that may rank; an unknown is neither zero nor perfect, it is simply not credited, and the
unknown share is reported):
    S_i   = sum_{d in P} w_d * u_id * 1[cell (i,d) rankable]
    U_i   = sum_{d in P} w_d * (u_id if rankable else 1)          # best case if every unknown primary objective were perfect (displayed only)
    gaps_i = {d in P : cell (i,d) not rankable}

Order (exact, deterministic): (-round(S_i,12), -round(feedback_i,12), not preferred_provider, known cost, familiarity rank, editorial order, model id).
familiarity rank is 0 for every candidate unless the user chose "beginner" or "proficient" (see familiarity.py); it only replaces list order among exact ties.
The ordering of two candidates depends only on those two candidates, so adding or removing any other candidate cannot change it.

Decision status (no tuned thresholds):
    no_eligible_candidates : M_q is empty
    needs_clarification    : the query is ambiguous in a way that changes the answer
    insufficient_evidence  : some objective in P is not rankable for the top candidate (the user's priority cannot be verified for it), OR
                             some other eligible candidate j has U_j > S_leader + rival_upper_epsilon (its unverified objectives could
                             still lift it above the leader, so the leader is not verified as best)
    indistinguishable      : the top candidates have exactly equal S and equal feedback; they are returned as a set
    qualified              : a strict leader exists but a rival overtakes it if <= safe_weight_shift of the weight moves (exact margin), or the
                             leader was separated only by the user's own feedback
    recommended            : strict leader, all of P evidenced for it, robust to the safe re-weighting
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from app.services.routing_engine.evidence import Cell
from app.services.routing_engine.policy import ALL_OBJECTIVES, FIT, OBJECTIVES, POLICY, ErPcrPolicy, validate_weights

EPS = 1e-9


def explicit_weights(base: Dict[str, float], adjustments: Sequence, defaults: Dict[str, float]) -> Tuple[Dict[str, float], List[str]]:
    """Weights the USER stated: base (saved/override/default) x explicit factors only, normalised. Returns (weights, prioritised objectives)."""
    e = {d: float(base.get(d, defaults[d])) for d in ALL_OBJECTIVES}
    for a in adjustments:
        if getattr(a, "origin", "explicit") == "explicit" and a.dimension in e and a.factor > 0:
            e[a.dimension] *= a.factor
    tot_e, tot_d = math.fsum(e.values()), math.fsum(defaults[d] for d in ALL_OBJECTIVES)
    # prioritised = the user's normalised share of d exceeds its default share (threshold-free: any increase over the default counts)
    prioritised = [d for d in OBJECTIVES if e[d] / tot_e > defaults[d] / tot_d + EPS]
    return validate_weights(e), prioritised


def primary_weights(explicit: Dict[str, float], prioritised: Sequence[str], policy: ErPcrPolicy = POLICY) -> Dict[str, float]:
    chosen = list(dict.fromkeys([*policy.default_primary, *prioritised]))        # the standing objectives, then whatever the user added
    if not chosen:
        return {FIT: 1.0}
    tot = math.fsum(explicit[d] for d in chosen)
    if tot <= 0:
        return {FIT: 1.0}
    f = policy.fit_share
    return {FIT: f, **{d: (1.0 - f) * explicit[d] / tot for d in chosen}}


def score(cells: Dict[str, Cell], weights: Dict[str, float]) -> Tuple[float, float, List[str]]:
    """(S, U, gaps): credited score, best-case score, primary objectives without rankable evidence."""
    s = u = 0.0
    gaps: List[str] = []
    for d, w in weights.items():
        c = cells.get(d)
        if c is not None and c.rankable:
            s += w * c.value  # type: ignore[operator]
            u += w * c.value  # type: ignore[operator]
        else:
            u += w
            gaps.append(d)
    return s, u, gaps


def order_key(s: float, feedback: float, preferred: bool, cost: Optional[float], editorial: int, model_id: str, policy: ErPcrPolicy = POLICY, familiarity_rank: int = 0):
    return (-round(s, policy.score_decimals), -round(feedback, policy.score_decimals), not preferred, cost if cost is not None else float("inf"), familiarity_rank, editorial, model_id)


def rival_bound_violations(leader_s: float, rivals: Sequence[Tuple[str, float, Sequence[str]]], policy: ErPcrPolicy = POLICY) -> List[Tuple[str, float, Sequence[str]]]:
    """Rivals (name, U_j, gaps_j) whose best case exceeds the leader's credited score S by more than rival_upper_epsilon. Pure."""
    return [r for r in rivals if r[1] > leader_s + policy.rival_upper_epsilon]


def status(*, n: int, tied_top: int, strict_leader: bool, gaps_top: Sequence[str], margin: Optional[float], feedback_decided: bool,
           needs_clarification: bool, rival_violations: Sequence[Tuple[str, float, Sequence[str]]] = (), leader_s: Optional[float] = None,
           policy: ErPcrPolicy = POLICY) -> Tuple[str, str]:
    """(decision_status, one-sentence reason). Pure function of already-computed facts."""
    if n == 0:
        return "no_eligible_candidates", "No candidate satisfied the mandatory requirements."
    if needs_clarification:
        return "needs_clarification", "The request is ambiguous in a way that changes the answer; clarify it before relying on this recommendation."
    rival_txt = ""
    if rival_violations:
        name, u_j, gaps_j = rival_violations[0]
        k = len(rival_violations) - 1
        more = f" (and {k} other candidate{'s' if k > 1 else ''})" if k else ""
        has, they = ("have", "they") if k else ("has", "it")
        rival_txt = (f"{name}{more} {has} no verified evidence for: {', '.join(gaps_j) or 'an objective you prioritised'}; "
                     f"if that evidence were perfect {they} could score up to {u_j:.3f}, above the leader's verified {leader_s:.3f}"
                     if leader_s is not None else f"{name}{more} could still outscore the leader if unverified objectives were perfect")
    if gaps_top:
        return "insufficient_evidence", ("The objectives you prioritised cannot be verified for the top candidate: " + ", ".join(gaps_top) +
                                        ". It is shown as the best-supported option, not as a verified winner." + (f" Also, {rival_txt}." if rival_txt else ""))
    if rival_violations:
        return "insufficient_evidence", ("The leader is not verified as best: " + rival_txt + ". It is shown as the best-supported option, not as a verified winner.")
    if n > 1 and tied_top > 1:
        return "indistinguishable", f"{tied_top} candidates are equally suitable on the evidence that may rank them; they are returned as a set."
    if n > 1 and feedback_decided:
        return "qualified", "Candidates were equally suitable on the evidence; your own past feedback separated them."
    if n > 1 and margin is not None and margin < policy.safe_weight_shift:
        return "qualified", (f"The lead depends on how objectives are weighted: moving {margin:.1%} of the weight would let a rival win "
                             f"(a lead should survive {policy.safe_weight_shift:.0%}).")
    return "recommended", "A single candidate leads on all the evidence that may rank candidates, and the lead survives re-weighting."
