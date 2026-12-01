"""The metric-evidence pipeline: what may rank, what stays unknown, and that no number is filled in or attached by model name.

Deterministic. No network, no database, no provider calls.
"""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import json
import math
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app.data.approved_ecosystem import approved_models
from app.services import model_registry
from app.services.routing_engine import cells as cells_mod, decision, normalization as N, registry_metrics as RM, scoring
from app.services.routing_engine.evidence import T0, T1, T1U, T2, T3, EvidenceRecord
from app.services.routing_engine.policy import FIT, POLICY
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 12, 1)
METRICS = ("quality", "cost", "latency", "reliability", "risk")
ALL_PRIORITIES = {"quality": 5, "cost": 5, "latency": 5, "reliability": 5, "risk": 5}
HAND_SET_FIELDS = ("estimated_quality", "estimated_cost", "estimated_latency", "reliability", "risk_level", "avg_latency_seconds")


def blank(model_id, **kw):
    """A newly discovered model: identity and capabilities only, no performance, price or privacy metadata."""
    base = dict(q=None, cost=None, latency=None, rel=None, risk=None, inp=None, out=None, avg_latency=0, prov={"capabilities": "provider_published"})
    return mk(model_id, **{**base, **kw})


def record(model_id, metric, value, *, tier=T2, day="2026-11-25", **kw):
    return EvidenceRecord(metric=metric, value=value, unit="test", source=kw.pop("source", "https://example.org/source"), tier=tier, model_id=model_id, date=day, **kw)


def run(models, store=None, overrides=None, p=None):
    p = p or profile()
    pr = prefs(p, weight_overrides=overrides)
    rows, _ = scoring.score_candidates(models, p, pr, evidence_store=store or {}, today=TODAY)
    return scoring.select(rows, pr, p), rows, pr


def cell(model, metric, store=None, **kw):
    return cells_mod.objective_cells(model, profile(), ecosystem=False, store=store or {}, today=TODAY, **kw)[metric]


class EveryMetricMissing(unittest.TestCase):
    def test_nothing_is_invented_and_no_recommendation_is_verified(self):
        sel, rows, _ = run([blank("new-a"), blank("new-b")], overrides=ALL_PRIORITIES)
        for r in rows:
            for d in METRICS:
                e = r.evidence[d]
                self.assertIsNone(r.utilities[d], d)
                self.assertEqual((e.status, e.raw_value, e.utility, e.used_in_ranking, e.confidence), ("unknown", None, None, False, 0.0), d)
                self.assertTrue(e.note, d)
            self.assertAlmostEqual(r.robust_score, POLICY.fit_share * r.utilities[FIT], places=9)       # only task fit is credited
            self.assertAlmostEqual(r.score_upper, r.robust_score + (1 - POLICY.fit_share), places=9)    # every gap counts only in the best case
            # equal weights: only objectives whose share rose above the default share join the ranking set (paper, P_r); every one of them is a gap
            self.assertEqual(sorted(r.evidence_gaps), ["cost", "latency", "risk"])
            self.assertEqual(set(r.score_weights), {FIT, *r.evidence_gaps})
        self.assertEqual(sel.decision_status, "insufficient_evidence")

    def test_a_new_model_needs_no_model_specific_rule(self):
        _, rows, _ = run([blank("vendor-nobody-has-heard-of-9000", provider="Brand New Lab")])
        self.assertEqual(rows[0].utilities[FIT], 1.0)
        self.assertEqual(rows[0].rank, 1)


class Risk(unittest.TestCase):
    def test_undocumented_handling_is_unknown_whatever_the_query_sensitivity(self):
        for query in ("What is the capital of France?", "My password = hunter2hunter2 login fails", "Summarise this confidential medical record"):
            c = cells_mod.objective_cells(blank("m"), profile(query), ecosystem=False, store={}, today=TODAY)["risk"]
            self.assertEqual((c.value, c.display_value, c.tier, c.status), (None, None, T0, "unknown"), query)

    def test_a_risk_record_holds_exposure_so_more_exposure_means_less_suitability(self):
        low = cell(blank("m"), "risk", {"m": [record("m", "risk", 0.1)]})
        high = cell(blank("m"), "risk", {"m": [record("m", "risk", 0.8)]})
        self.assertEqual((low.value, high.value), (0.9, 0.2))
        self.assertEqual((low.display_value, high.display_value), (0.1, 0.8))

    def test_privacy_evidence_uses_the_365_day_window(self):
        self.assertEqual(cell(blank("m"), "risk", {"m": [record("m", "risk", 0.1, day="2026-01-10")]}).freshness, "fresh")
        self.assertEqual(cell(blank("m"), "risk", {"m": [record("m", "risk", 0.1, day="2025-10-01")]}).status, "stale")


class Tiers(unittest.TestCase):
    def test_each_tier_has_its_status_and_only_t1_and_above_rank(self):
        expected = {T3: ("measured", True), T2: ("documented", True), T1: ("estimated", True), T1U: ("unverified", False), T0: ("unknown", False)}
        for tier, (status, rankable) in expected.items():
            c = cell(blank("m"), "quality", {"m": [record("m", "quality", 0.7, tier=tier)]})
            self.assertEqual((c.status, c.rankable), (status, rankable), tier)

    def test_stale_estimate_stops_ranking_and_undated_measurement_is_documented(self):
        stale = cell(blank("m"), "quality", {"m": [record("m", "quality", 0.7, tier=T1, day="2025-01-01")]})
        self.assertEqual((stale.status, stale.tier, stale.rankable, stale.display_value), ("stale", T1U, False, 0.7))
        undated = cell(blank("m"), "quality", {"m": [record("m", "quality", 0.7, tier=T3, day=None)]})
        self.assertEqual((undated.tier, undated.freshness), (T2, "undated"))

    def test_telemetry_kind_uses_the_30_day_window(self):
        r = record("m", "latency", 2.0, tier=T3, day="2026-10-20", kind="telemetry")
        self.assertEqual(cell(blank("m"), "latency", {"m": [r]}).freshness, "stale")
        self.assertEqual(cell(blank("m"), "latency", {"m": [record("m", "latency", 2.0, tier=T3, day="2026-10-20")]}).freshness, "fresh")   # benchmark: 180 days

    def test_task_scope_and_model_id_must_match(self):
        store = {"m": [record("m", "quality", 0.9, scope="translation"), record("other", "quality", 0.9)]}
        self.assertEqual(cell(blank("m"), "quality", store).status, "unknown")


class ConflictsAndInvalidValues(unittest.TestCase):
    def test_equally_strong_sources_that_disagree_do_not_rank(self):
        store = {"m": [record("m", "quality", 0.9, source="A"), record("m", "quality", 0.4, source="B")]}
        c = cell(blank("m"), "quality", store)
        self.assertEqual((c.status, c.rankable, c.display_value), ("conflicting", False, None))
        self.assertIn("0.4", c.note)
        self.assertEqual(c.source, "A; B")

    def test_newer_or_stronger_evidence_resolves_a_disagreement(self):
        newer = {"m": [record("m", "quality", 0.9, day="2026-11-01"), record("m", "quality", 0.4, day="2026-11-28")]}
        self.assertEqual(cell(blank("m"), "quality", newer).value, 0.4)
        stronger = {"m": [record("m", "quality", 0.9, tier=T3), record("m", "quality", 0.4, tier=T2)]}
        self.assertEqual(cell(blank("m"), "quality", stronger).value, 0.9)

    def test_out_of_range_values_are_invalid_and_do_not_rank(self):
        for metric, bad in (("quality", 1.4), ("quality", -0.1), ("reliability", float("nan")), ("cost", -1.0), ("latency", 0.0), ("latency", float("inf")), ("risk", 2.0)):
            c = cell(blank("m"), metric, {"m": [record("m", metric, bad)]})
            self.assertEqual((c.status, c.rankable, c.value), ("invalid", False, None), (metric, bad))

    def test_an_invalid_record_does_not_displace_a_valid_one(self):
        store = {"m": [record("m", "quality", 7.0, tier=T3), record("m", "quality", 0.6, tier=T2)]}
        self.assertEqual(cell(blank("m"), "quality", store).value, 0.6)


class Normalisation(unittest.TestCase):
    def test_direction_anchors_saturation_and_zero(self):
        self.assertEqual((N.cost_utility(0.0), N.cost_utility(1e-9), N.cost_utility(5.0)), (1.0, 1.0, 0.0))
        self.assertGreater(N.cost_utility(0.001), N.cost_utility(0.01))
        self.assertGreater(N.latency_utility(1.0), N.latency_utility(10.0))
        self.assertEqual((N.latency_utility(0.05), N.latency_utility(600)), (1.0, 0.0))
        self.assertEqual((N.risk_suitability(0.0), N.risk_suitability(1.0)), (1.0, 0.0))

    def test_an_outlier_cannot_move_any_other_candidate(self):
        store = {"a": [record("a", "latency", 2.0)], "b": [record("b", "latency", 4.0)], "z": [record("z", "latency", 100000.0)]}
        _, without, _ = run([blank("a"), blank("b")], store, {"latency": 10})
        _, with_outlier, _ = run([blank("a"), blank("b"), blank("z")], store, {"latency": 10})
        self.assertEqual({r.model_id: r.utilities["latency"] for r in without}, {r.model_id: r.utilities["latency"] for r in with_outlier if r.model_id != "z"})

    def test_constant_values_give_equal_utilities_and_an_honest_tie(self):
        store = {m: [record(m, "latency", 3.0)] for m in ("a", "b", "c")}
        sel, rows, _ = run([blank("a"), blank("b"), blank("c")], store, {"latency": 10})
        self.assertEqual(len({r.utilities["latency"] for r in rows}), 1)
        self.assertEqual((sel.decision_status, sel.weight_margin), ("indistinguishable", 0.0))


class PartialEvidence(unittest.TestCase):
    def test_score_credits_only_rankable_primary_objectives_and_bound_adds_the_rest(self):
        store = {"a": [record("a", "quality", 0.8)]}
        _, rows, pr = run([blank("a")], store, {"quality": 10, "latency": 10})
        r = rows[0]
        w = r.score_weights
        self.assertAlmostEqual(w[FIT], 0.55)
        self.assertAlmostEqual(w["quality"] + w["latency"], 0.45)
        self.assertAlmostEqual(w["quality"], w["latency"])
        self.assertAlmostEqual(r.robust_score, w[FIT] * r.utilities[FIT] + w["quality"] * 0.8, places=9)
        self.assertAlmostEqual(r.score_upper, r.robust_score + w["latency"], places=9)
        self.assertEqual(r.evidence_gaps, ["latency"])
        self.assertAlmostEqual(r.confidence, w[FIT] + w["quality"], places=4)                    # evidence coverage of the primary weight

    def test_the_upper_bound_never_changes_the_order(self):
        store = {"sure": [record("sure", "quality", 0.9)], "unknown": []}
        _, rows, _ = run([blank("unknown"), blank("sure")], store, {"quality": 10})
        self.assertEqual([r.model_id for r in rows], ["sure", "unknown"])
        self.assertGreater(rows[1].score_upper, rows[0].robust_score)

    def test_rival_upper_bound_rule_is_switchable_and_only_affects_the_status(self):
        store = {"sure": [record("sure", "quality", 0.2)]}
        on, rows_on, _ = run([blank("sure"), blank("unknown")], store, {"quality": 10})
        with patch.object(scoring, "POLICY", type(POLICY)(rival_upper_bound_rule=False, default_primary=())):
            off, rows_off, _ = run([blank("sure"), blank("unknown")], store, {"quality": 10})
        self.assertEqual([r.model_id for r in rows_on], [r.model_id for r in rows_off])
        self.assertEqual(on.decision_status, "insufficient_evidence")
        self.assertNotEqual(off.decision_status, "insufficient_evidence")


class CostEvidence(unittest.TestCase):
    def test_endpoint_list_prices_give_a_named_estimate(self):
        c = cell(blank("m", inp=2.0, out=10.0), "cost", request_cost_usd=0.006)
        self.assertEqual((c.tier, c.status), (T1, "estimated"))
        self.assertTrue(c.method.startswith("request_cost_v1"))
        self.assertEqual(c.display_value, 0.006)

    def test_an_aggregator_price_list_is_named_provenance_but_its_zero_is_not_free(self):
        paid = blank("m", inp=2.0, out=10.0, prov={"pricing": "aggregator_reported"})
        self.assertTrue(cell(paid, "cost", request_cost_usd=0.006).rankable)
        zero = blank("m", inp=0.0, out=0.0, prov={"pricing": "aggregator_reported"})
        c = cell(zero, "cost", request_cost_usd=0.0)
        self.assertEqual((c.rankable, c.status), (False, "unverified"))

    def test_price_freshness_comes_from_the_price_date_not_a_catalogue_refresh(self):
        m = blank("m", inp=2.0, out=10.0).model_copy(update={"metric_dates": {"pricing": "2025-08-01"}, "last_verified_at": "2026-12-01T00:00:00+00:00"})
        c = cell(m, "cost", request_cost_usd=0.006)
        self.assertEqual((c.date, c.freshness, c.rankable), ("2025-08-01", "stale", False))

    def test_unknown_price_is_not_free(self):
        c = cell(blank("m"), "cost")
        self.assertEqual((c.value, c.display_value, c.status), (None, None, "unknown"))


def bench(metric, value, day="2026-11-26 06:00:00", source="artificial_analysis", **kw):
    return {"metric": metric, "value": value, "source": source, "retrieved_at": day, "attribution": "Data: Example Source", "url": "https://example.org/api", **kw}


class RegistryReferences(unittest.TestCase):
    def test_speed_figures_are_never_turned_into_latency(self):
        refs = RM.references([bench("aa_time_to_first_answer_token", 1.5), bench("aa_output_tokens_per_second", 100.0)])
        self.assertTrue(all("never converted into latency" in r["note"] for r in refs))
        for removed in ("latency_record", "reference_cost_record", "records"):
            self.assertFalse(hasattr(RM, removed), removed)

    def test_unscoped_benchmarks_are_references_that_say_why_they_do_not_rank(self):
        out = RM.references([bench("some_general_index", 46.6, name="General index")])
        self.assertEqual((out[0]["label"], out[0]["value"], out[0]["source"], out[0]["date"]), ("General index", 46.6, "Data: Example Source", "2026-11-26"))
        self.assertIn("does not rank", out[0]["note"])

    def test_another_routes_price_is_shown_but_never_ranks(self):
        offers = [{"provider": "Aggregator", "model_id": "dev/m", "input_per_million": 2.0, "output_per_million": 10.0, "authority": "aggregator_reported", "listed": True},
                  {"provider": "Dev", "model_id": "m", "input_per_million": None, "output_per_million": None, "listed": True}]
        refs = RM.route_price_references(offers, "m", "Dev")
        self.assertEqual([r["label"] for r in refs], ["Price via Aggregator"])
        m = blank("m").model_copy(update={"registry": {"references": refs}})
        _, rows, _ = run([m], overrides={"cost": 10})
        self.assertEqual((rows[0].utilities["cost"], rows[0].references), (None, refs))


class NoHardCodedScores(unittest.TestCase):
    def test_no_shipped_model_entry_carries_a_performance_number(self):
        for m in [*approved_models(), *model_registry.get_all_applications()]:
            for f in HAND_SET_FIELDS:
                self.assertFalse(getattr(m, f), f"{m.model_id}.{f}={getattr(m, f)}")

    def test_the_seed_catalogue_carries_published_facts_only(self):
        rows = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "seed_catalog.json").read_text())["models"]
        for row in rows:
            for f in HAND_SET_FIELDS:
                self.assertIsNone(row.get(f), f"{row['model_id']}.{f}")

    def test_scores_do_not_depend_on_what_a_model_or_provider_is_called(self):
        store = lambda i: {i: [record(i, "quality", 0.7), record(i, "latency", 3.0), record(i, "cost", 0.002)]}
        results = []
        for model_id, provider in (("gpt-famous", "OpenAI"), ("claude-famous", "Anthropic"), ("zzz-unheard-of", "Nobody")):
            _, rows, _ = run([blank(model_id, provider=provider)], store(model_id), ALL_PRIORITIES)
            results.append((rows[0].utilities, rows[0].robust_score, rows[0].score_upper))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])


class AllInsufficient(unittest.TestCase):
    def test_a_conclusive_recommendation_is_withheld(self):
        sel, rows, _ = run([blank("a"), blank("b"), blank("c")], overrides={"reliability": 10})
        self.assertEqual(sel.decision_status, "insufficient_evidence")
        self.assertTrue(all(r.evidence_gaps == ["reliability"] for r in rows))
        self.assertIn("reliability", sel.decision_reason)
        self.assertLessEqual(sel.confidence_value, 0.45)


class PayloadIsTheSingleSourceOfTruth(unittest.TestCase):
    def test_every_cell_carries_what_the_interface_needs(self):
        store = {"a": [record("a", "quality", 0.8, url="https://example.org/q", method="held-out suite")]}
        _, rows, _ = run([blank("a")], store, {"quality": 10})
        e = rows[0].evidence["quality"]
        self.assertEqual((e.status, e.utility, e.raw_value, e.url, e.method, e.used_in_ranking), ("documented", 0.8, 0.8, "https://example.org/q", "held-out suite", True))

    def test_the_decision_records_the_policy_it_used(self):
        from app.services.routing_engine.types import ScoringConfig
        cfg = ScoringConfig()
        self.assertEqual((cfg.version, cfg.policy["fit_share"], cfg.policy["safe_weight_shift"], cfg.policy["rival_upper_bound_rule"]), ("3.1.0", 0.55, 0.10, True))


if __name__ == "__main__":
    unittest.main()
