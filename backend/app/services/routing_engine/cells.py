"""Turn a registry entry (plus optional observed telemetry and evidence records) into one evidenced Cell per objective.

Rule of thumb: a value may rank only if it is documented, measured, or an estimate with a named process. A number with no named source or method is
carried for DISPLAY (value=None, display_value=<the number>) and never enters a score. A missing value stays missing: nothing here invents a default.

No rule in this module names a model, a product or a provider: every candidate goes through the same code.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Dict, List, Optional

from app.schemas.model import ModelMetadata
from app.services.routing_engine import normalization as N
from app.services.routing_engine.evidence import (
    Cell, EvidenceRecord, T0, T1, T1U, T2, T3, effective_tier, freshness, parse_date, quality_scopes, records_for,
)
from app.services.routing_engine.observed import MIN_SAMPLES, ObservedStats
from app.services.routing_engine.policy import POLICY, ErPcrPolicy
from app.services.routing_engine.types import QueryProfileV2

ALLOWED_PRIVACY = {"provider_documented_restricted", "customer_controlled"}
MEASURED = {"measured", "observed", "benchmark", "provider_reported"}
DOCUMENTED = {"provider_published", "vendor_published", "curated_pricing_category"}
DOCUMENTED_PRICING = DOCUMENTED | {"aggregator_reported"}          # an aggregator's published price list is a registry value with named provenance
METRIC_KIND = {"quality": "benchmark", "cost": "pricing", "latency": "benchmark", "reliability": "telemetry", "risk": "privacy"}
COST_METHOD = "request_cost_v1: estimated input tokens x published input price + estimated output tokens x published output price"


def _record_utility(dim: str, value: Optional[float]) -> Optional[float]:
    """Utility in [0,1] (higher = better) of an evidence record's raw value. Cost records are USD per request and latency records are seconds, so they
    go through the fixed log anchors; a risk record holds EXPOSURE (higher = riskier) and is inverted; quality and reliability records are already on a
    documented 0-1 scale where higher is better. Invalid values are unknown (None)."""
    if dim == "cost":
        return N.cost_utility(value)
    if dim == "latency":
        return N.latency_utility(value)
    if dim == "risk":
        return N.risk_suitability(value)
    return N.unit_interval(value)


def _from_record(dim: str, r: EvidenceRecord, policy: ErPcrPolicy, today: Optional[date]) -> Cell:
    fr = freshness(r.date, policy.freshness_for(r.kind or METRIC_KIND[dim]), today)
    tier = effective_tier(r.tier, fr)
    utility = _record_utility(dim, r.value)
    lo, hi = (r.uncertainty or (None, None))
    note = r.rationale or r.method or ""
    if lo is not None:
        note = (note + " " if note else "") + f"source-supplied range [{lo}, {hi}]"
    if utility is None:
        note = "The recorded value is outside the valid range for this metric, so it is not used. " + note
    return Cell(dim, utility if tier >= T1 else None, tier, display_value=r.value, unit=r.unit, source=r.source, date=r.date, freshness=fr, note=note.strip(),
                sample_size=r.sample_size, method=r.method, url=r.url, scope=r.scope, problem=None if utility is not None else "invalid")


def _best_record(dim: str, records: List[EvidenceRecord], policy: ErPcrPolicy, today: Optional[date]) -> Cell:
    """Strongest valid record; among equals the newest, then the larger sample. Equally strong and equally recent records that disagree are conflicting."""
    cells = [_from_record(dim, r, policy, today) for r in records]
    valid = [c for c in cells if c.problem is None] or cells

    def strength(c: Cell):
        return (c.tier, parse_date(c.date) or date.min, c.sample_size or 0)
    best = max(valid, key=strength)
    peers = [c for c in valid if strength(c) == strength(best)]
    utilities = [_record_utility(dim, c.display_value) for c in peers]
    if best.problem is None and len(peers) > 1 and max(utilities) - min(utilities) > policy.evidence_conflict_tolerance:
        values = ", ".join(sorted({f"{c.display_value:g}" for c in peers}))
        return Cell(dim, None, T1U, display_value=None, unit=best.unit, source="; ".join(sorted({c.source or "unnamed" for c in peers})), date=best.date,
                    freshness=best.freshness, note=f"Equally strong sources disagree ({values}); shown as a conflict and not used to rank.", problem="conflicting")
    return best


def _display(dim: str, v: Optional[float], unit: str, note: str, missing_note: str) -> Cell:
    if v is None or not math.isfinite(v):
        return Cell(dim, None, T0, note=missing_note)
    return Cell(dim, None, T1U, display_value=round(float(v), 4), unit=unit, freshness="n/a", note=note)


def _metric_date(m: ModelMetadata, kind: str) -> Optional[str]:
    """The date this model's own evidence of that kind was verified. A catalogue refresh time is not an evidence date, so it is never used here."""
    return (m.metric_dates or {}).get(kind)


def objective_cells(m: ModelMetadata, profile: QueryProfileV2, *, ecosystem: bool, observed: Optional[ObservedStats] = None, request_cost_usd: Optional[float] = None,
                    store: Optional[Dict[str, List[EvidenceRecord]]] = None, policy: ErPcrPolicy = POLICY, today: Optional[date] = None) -> Dict[str, Cell]:
    store = store or {}
    task = getattr(profile, "task_type", None)
    prov = m.metric_provenance or {}
    src = m.provider_source or m.external_url
    cells: Dict[str, Cell] = {}

    # A PROXY record describes the product's own model family in its PRIMARY role (Gemini's chat models for the conversational category). It says nothing about
    # the same product in a SECONDARY role (Gemini making slides, Gemini in a coding category), so it is not applied there: that role is UNKNOWN, exactly as it
    # is for the specialists that compete with it. Without this rule a general assistant out-scored every specialist in their own category only because
    # reliability and safety proxies existed for it and not for them.
    secondary_role = bool(ecosystem and profile.category is not None and getattr(m, "ecosystem_category", None) not in (None, profile.category.category))

    def rec(metric: str) -> Optional[Cell]:
        # quality evidence is task-specific: the first scope that has records wins (see evidence.quality_scopes); other objectives use the task scope
        for scope in (quality_scopes(profile) if metric == "quality" else [task]):
            rs = records_for(store, m.model_id, scope, metric)
            if secondary_role:
                rs = [r for r in rs if r.evidence_class != "PROXY"]
            if rs:
                return _best_record(metric, rs, policy, today)
        return None

    # quality: only benchmark/measured provenance may rank
    c = rec("quality")
    if c is None:
        q = m.estimated_quality
        if q is not None and prov.get("quality") in {"benchmark", "measured"}:
            dated = _metric_date(m, "benchmark")
            fr = freshness(dated, policy.freshness_for("benchmark"), today)
            c = Cell("quality", N.unit_interval(q), effective_tier(T2, fr), display_value=q, unit="0-1 benchmark score", source=src, date=dated, freshness=fr)
        elif q is not None and prov.get("quality") == "benchmark_reported":
            c = _display("quality", q, "0-1 general benchmark index", "A general benchmark index reported by an independent source. It was not measured on this kind of task, so it does not rank quality.", "")
        else:
            c = _display("quality", q, "0-1 unverified value", "No named source or method; shown, not used to rank",
                         "No verified quality measurement for this kind of task is recorded for this model.")
    cells["quality"] = c

    # cost
    c = rec("cost")
    if c is None:
        classes = dict(policy.access_class_utility)
        pricing_basis = prov.get("pricing", "provider_published")
        free_by_aggregator = pricing_basis == "aggregator_reported" and m.input_price_per_million == 0 and m.output_price_per_million == 0
        if ecosystem and m.pricing_category in classes:
            dated = _metric_date(m, "pricing")
            fr = freshness(dated, policy.freshness_for("pricing"), today)
            c = Cell("cost", classes[m.pricing_category], effective_tier(T2, fr), display_value=classes[m.pricing_category], unit="0-1 access class", source=src, date=dated, freshness=fr,
                     note=f"documented access class: {m.pricing_category.replace('_', ' ')} (an ordering of access terms, not a price)",
                     method="access_class_v1: fixed ordinal utility of the documented access class")
        elif not ecosystem and request_cost_usd is not None and free_by_aggregator:
            c = Cell("cost", None, T1U, display_value=0.0, unit="USD/request", source=src, freshness="n/a",
                     note="An aggregator lists this route at zero. Free routes are usually rate limited, so this is not treated as a verified price of zero.")
        elif not ecosystem and request_cost_usd is not None and pricing_basis in DOCUMENTED_PRICING | {"unavailable"} and m.input_price_per_million is not None:
            dated = _metric_date(m, "pricing")
            fr = freshness(dated, policy.freshness_for("pricing"), today)
            c = Cell("cost", N.cost_utility(request_cost_usd), effective_tier(T1, fr), display_value=request_cost_usd, unit="USD/request (estimated)", source=src, date=dated, freshness=fr,
                     note=f"From {'aggregator-listed' if pricing_basis == 'aggregator_reported' else 'published'} unit prices (${m.input_price_per_million:g} input, ${m.output_price_per_million:g} output per million tokens) "
                          "and estimated token counts; not a billed amount", method=COST_METHOD)
        elif ecosystem:
            c = Cell("cost", None, T0, note="No documented access class is recorded for this product.")
        else:
            c = Cell("cost", None, T0, note="No published unit prices are recorded for this route.")
    cells["cost"] = c

    # latency: an evidence record, observed telemetry, then a measured/provider-reported figure. Nothing else may rank.
    c = rec("latency")
    if c is None:
        if observed is not None and observed.samples >= MIN_SAMPLES and observed.latency_p50_seconds:
            c = Cell("latency", N.latency_utility(observed.latency_p50_seconds), T3, display_value=observed.latency_p50_seconds, unit="seconds (observed p50)", source="AI Compass telemetry",
                     freshness="fresh", note=f"{observed.samples} observed requests in the last {observed.window_days} days", sample_size=observed.samples)
        elif m.avg_latency_seconds and m.avg_latency_seconds > 0 and prov.get("latency") in MEASURED:
            dated = _metric_date(m, "benchmark")
            fr = freshness(dated, policy.freshness_for("benchmark"), today)
            c = Cell("latency", N.latency_utility(m.avg_latency_seconds), effective_tier(T2, fr), display_value=m.avg_latency_seconds, unit="seconds", source=src, date=dated, freshness=fr)
        else:
            c = _display("latency", m.avg_latency_seconds if m.avg_latency_seconds else None, "seconds (unverified)", "No named source or method; shown, not used to rank",
                         "No measured or documented response time is recorded for this model.")
    cells["latency"] = c

    # reliability
    c = rec("reliability")
    if c is None:
        if observed is not None and observed.samples >= MIN_SAMPLES and observed.success_lower_bound is not None:
            c = Cell("reliability", N.unit_interval(observed.success_lower_bound), T3, display_value=observed.success_lower_bound, unit="Wilson lower bound of observed success", source="AI Compass telemetry",
                     freshness="fresh", note=f"{observed.successes}/{observed.samples} successful in {observed.window_days} days", sample_size=observed.samples)
        elif m.reliability is not None and prov.get("reliability") in {"measured", "observed"}:
            dated = _metric_date(m, "telemetry")
            fr = freshness(dated, policy.freshness_for("telemetry"), today)
            c = Cell("reliability", N.unit_interval(m.reliability), effective_tier(T2, fr), display_value=m.reliability, unit="0-1 measured success rate", source=src, date=dated, freshness=fr)
        else:
            c = _display("reliability", m.reliability, "0-1 unverified value", "No named source or method; shown, not used to rank",
                         "No measured success rate or uptime record exists for this model.")
    cells["reliability"] = c

    # risk: suitability = 1 - exposure, and only where data handling is actually evidenced. The query's sensitivity describes the REQUEST, not any model,
    # so it is never turned into a model score: undocumented handling is unknown (neither safe nor unsafe).
    c = rec("risk")
    if c is None:
        if m.data_handling_status in ALLOWED_PRIVACY:
            dated = _metric_date(m, "privacy")
            fr = freshness(dated, policy.freshness_for("privacy"), today)
            tier = effective_tier(T2, fr)
            c = Cell("risk", N.risk_suitability(0.0) if tier >= T1 else None, tier, display_value=1.0, unit="0-1 data-handling suitability", source=src, date=dated, freshness=fr,
                     note="documented restricted data handling")
        else:
            c = Cell("risk", None, T0, note="No documented data-handling, privacy or security evidence is recorded for this model. This does not mean it is unsafe, or that it is safe.")
    cells["risk"] = c
    return cells
