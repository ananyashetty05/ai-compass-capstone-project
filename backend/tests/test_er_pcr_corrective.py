"""Corrective phase (F-1, F-3): raw USD / seconds evidence records use the fixed log anchors; weight_stability is null whenever no margin exists.
Expected values are computed here from the frozen formula (not from the implementation). In-memory fixtures only: the real evidence store is never touched."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import math
import unittest
from datetime import date, timedelta

from app.data.evidence_records import RECORDS
from app.services.routing_engine.policy import POLICY
from app.services.routing_engine import cells, scoring
from app.services.routing_engine.evidence import EvidenceRecord, T1, T2, T3
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 11, 26)


def cost_u(c):          # frozen spec: anchors 1e-5 (best) .. 0.1 (worst) USD/request, log-linear, clamped; 0 -> 1
    return 1.0 if c == 0 else max(0.0, min(1.0, 1 - (math.log10(c) - math.log10(1e-5)) / (math.log10(0.1) - math.log10(1e-5))))


def lat_u(s):           # anchors 0.2 .. 60 s
    return max(0.0, min(1.0, 1 - (math.log10(s) - math.log10(0.2)) / (math.log10(60) - math.log10(0.2))))


def rec(metric, value, tier=T3, d="2026-11-20", mid="m"):
    return EvidenceRecord(metric=metric, value=value, unit="raw", source="synthetic fixture", tier=tier, model_id=mid, date=d, method="fixture")


def cell(metric, value, **kw):
    mid = kw.get("mid", "m")
    return cells.objective_cells(mk(mid), profile(), ecosystem=False, store={mid: [rec(metric, value, **kw)]}, today=TODAY)[metric]


class RawCostLatencyRecords(unittest.TestCase):
    def test_cost_records_use_the_fixed_log_anchors(self):
        for c in (1e-5, 3e-5, 1e-4, 1e-3, 0.003, 0.01, 0.1):
            self.assertAlmostEqual(cell("cost", c).value, cost_u(c), places=6, msg=c)

    def test_cost_boundaries_and_saturation(self):
        self.assertAlmostEqual(cell("cost", 1e-5).value, 1.0, places=9)       # best anchor
        self.assertAlmostEqual(cell("cost", 0.1).value, 0.0, places=9)        # worst anchor
        self.assertEqual(cell("cost", 1e-8).value, 1.0)                        # cheaper than the best anchor saturates
        self.assertEqual(cell("cost", 0.5).value, 0.0)                         # dearer than the worst anchor saturates
        self.assertEqual(cell("cost", 25.0).value, 0.0)
        self.assertEqual(cell("cost", 0).value, 1.0)                           # free

    def test_a_raw_dollar_amount_is_never_read_as_a_utility(self):
        self.assertNotEqual(cell("cost", 0.5).value, 0.5)
        self.assertNotAlmostEqual(cell("cost", 0.003).value, 0.003, places=2)
        self.assertGreater(cell("cost", 0.003).value, 0.3)

    def test_latency_records_use_the_fixed_log_anchors(self):
        for s in (0.2, 0.5, 1.0, 2.0, 12.0, 60.0):
            self.assertAlmostEqual(cell("latency", s).value, lat_u(s), places=6, msg=s)

    def test_latency_boundaries_and_saturation(self):
        self.assertAlmostEqual(cell("latency", 0.2).value, 1.0, places=9)
        self.assertAlmostEqual(cell("latency", 60.0).value, 0.0, places=9)
        self.assertEqual(cell("latency", 0.01).value, 1.0)
        self.assertEqual(cell("latency", 600.0).value, 0.0)

    def test_two_seconds_is_rankable_not_unknown(self):
        c = cell("latency", 2.0)
        self.assertTrue(c.rankable)
        self.assertAlmostEqual(c.value, lat_u(2.0), places=6)

    def test_invalid_values_stay_unknown_and_unrankable(self):
        for metric, bad in (("cost", float("nan")), ("cost", float("inf")), ("cost", -0.01), ("cost", float("-inf")),
                            ("latency", float("nan")), ("latency", float("inf")), ("latency", -1.0), ("latency", 0.0)):
            c = cell(metric, bad)
            self.assertIsNone(c.value, (metric, bad))
            self.assertFalse(c.rankable, (metric, bad))

    def test_raw_value_is_displayed_unchanged(self):
        self.assertEqual(cell("cost", 0.003).display_value, 0.003)
        self.assertEqual(cell("latency", 2.0).display_value, 2.0)

    def test_tier_provenance_and_freshness_rules_are_preserved(self):
        fresh = cell("cost", 0.003, tier=T3)
        self.assertEqual((fresh.tier, fresh.freshness, fresh.source), (T3, "fresh", "synthetic fixture"))
        old = (TODAY - timedelta(days=91)).isoformat()                          # pricing window is 90 days
        self.assertEqual(cell("cost", 0.003, tier=T3, d=old).tier, T2)          # stale: demoted one tier, still rankable
        self.assertAlmostEqual(cell("cost", 0.003, tier=T3, d=old).value, cost_u(0.003), places=6)
        self.assertEqual(cell("cost", 0.003, tier=T2, d=old).tier, T1)
        self.assertTrue(cell("cost", 0.003, tier=T2, d=old).rankable)
        dead = cell("cost", 0.003, tier=T1, d=old)                              # T1 demoted below the ranking floor
        self.assertFalse(dead.rankable)
        self.assertIsNone(dead.value)
        self.assertEqual(cell("cost", 0.003, tier=T3, d=None).tier, T2)         # undated measurement counts as documented

    def test_other_metrics_keep_the_unit_interval_rule(self):
        self.assertEqual(cell("reliability", 0.9).value, 0.9)
        self.assertEqual(cell("quality", 0.7).value, 0.7)
        self.assertIsNone(cell("reliability", 1.5).value)
        self.assertIsNone(cell("quality", -0.1).value)

    def test_ranking_follows_raw_cost_not_raw_numbers(self):
        # cheap = $0.0005, dear = $0.5. Read as utilities these would be 0.0005 vs 0.5 and the dear model would win.
        a, b = mk("cheap", caps=["coding"], tasks=["coding"]), mk("dear", caps=["coding"], tasks=["coding"])
        p = profile("Write a Python function that sorts a list.")
        pr = prefs(p, weight_overrides={"cost": 0.45})
        store = {"cheap": [rec("cost", 0.0005, mid="cheap")], "dear": [rec("cost", 0.5, mid="dear")]}
        rows, _ = scoring.score_candidates([b, a], p, pr, evidence_store=store, today=TODAY)
        sel = scoring.select(rows, pr, p)
        self.assertEqual([r.model_id for r in rows], ["cheap", "dear"])
        self.assertAlmostEqual(rows[0].score_exact, 0.55 + 0.45 * cost_u(0.0005), places=6)
        self.assertAlmostEqual(rows[1].score_exact, 0.55, places=9)
        self.assertEqual(sel.decision_status, "recommended")

    def test_latency_priority_follows_raw_seconds(self):
        a, b = mk("fast", caps=["coding"], tasks=["coding"]), mk("slow", caps=["coding"], tasks=["coding"])
        p = profile("Write a Python function that sorts a list.")
        pr = prefs(p, weight_overrides={"latency": 0.45})
        store = {"fast": [rec("latency", 0.8, mid="fast")], "slow": [rec("latency", 30.0, mid="slow")]}
        rows, _ = scoring.score_candidates([b, a], p, pr, evidence_store=store, today=TODAY)
        scoring.select(rows, pr, p)
        self.assertEqual([r.model_id for r in rows], ["fast", "slow"])
        self.assertAlmostEqual(rows[0].score_exact, 0.55 + 0.45 * lat_u(0.8), places=6)
        self.assertAlmostEqual(rows[1].score_exact, 0.55 + 0.45 * lat_u(30.0), places=6)

    def test_ecosystem_access_class_proxy_is_unchanged(self):
        m = mk("eco", caps=["coding"], tasks=["coding"]).model_copy(update={"pricing_category": "free_tier_limited"})
        c = cells.objective_cells(m, profile(), ecosystem=True, store={}, today=TODAY)["cost"]
        self.assertEqual((c.value, c.tier), (0.75, T2))
        self.assertEqual(dict(POLICY.access_class_utility), {"completely_free": 1.0, "self_hosted_open_weight": 1.0, "free_tier_limited": 0.75, "pay_as_you_go": 0.5, "paid_subscription": 0.3})

    def test_the_real_evidence_store_is_still_empty(self):
        self.assertEqual(RECORDS, {})


class LivePoolWeightStability(unittest.TestCase):
    Q = "Write a Python function that sorts a list."

    def run_pool(self, models, store, overrides=None):
        p = profile(self.Q)
        pr = prefs(p, weight_overrides=overrides)
        rows, _ = scoring.score_candidates(models, p, pr, evidence_store=store, today=TODAY)
        return scoring.select(rows, pr, p)

    def test_fit_only_has_no_margin_and_no_stability(self):
        s = self.run_pool([mk("a", caps=["coding"], tasks=["coding"]), mk("b", caps=["translation"], tasks=["translation"])], {})
        self.assertIsNone(s.weight_margin)
        self.assertIsNone(s.weight_stability)

    def test_dominating_leader_has_no_margin_and_no_stability(self):
        a, b = mk("a", caps=["coding"], tasks=["coding"]), mk("b", caps=["translation"], tasks=["translation"])      # a is strictly ahead on fit AND on cost
        s = self.run_pool([a, b], {"a": [rec("cost", 0.0005, mid="a")], "b": [rec("cost", 0.05, mid="b")]}, {"cost": 0.45})
        self.assertEqual(s.decision_status, "recommended")
        self.assertIsNone(s.weight_margin)
        self.assertIsNone(s.weight_stability)

    def test_single_candidate_has_no_stability(self):
        self.assertIsNone(self.run_pool([mk("a", caps=["coding"], tasks=["coding"])], {}).weight_stability)

    def test_stability_is_margin_over_safe_shift_wherever_a_margin_exists(self):
        a = mk("a", caps=["coding"], tasks=["coding"]); b = mk("b", caps=["translation"], tasks=["translation"])   # fit 1.0 vs 0.0
        p = profile(self.Q)
        fits = {m.model_id: scoring.task_fit(m, p) for m in (a, b)}
        hi, lo = (a, b) if fits["a"] >= fits["b"] else (b, a)
        self.assertGreater(fits[hi.model_id], fits[lo.model_id])
        # leader: higher fit, worse cost; rival: lower fit, best cost -> a genuine, finite margin
        store = {hi.model_id: [rec("cost", 0.002, mid=hi.model_id)], lo.model_id: [rec("cost", 1e-5, mid=lo.model_id)]}
        s = self.run_pool([hi, lo], store, {"cost": 0.45})
        self.assertIsNotNone(s.weight_margin)
        self.assertAlmostEqual(s.weight_stability, round(min(1.0, s.weight_margin / 0.10), 3), places=3)

    def test_exact_tie_reports_zero_margin_and_zero_stability(self):
        s = self.run_pool([mk("a", caps=["coding"], tasks=["coding"]), mk("b", caps=["coding"], tasks=["coding"])], {})
        self.assertEqual(s.decision_status, "indistinguishable")
        self.assertEqual((s.weight_margin, s.weight_stability), (0.0, 0.0))

    def test_stability_is_null_exactly_when_margin_is_null_across_fixtures(self):
        import random
        rng = random.Random(7)
        for _ in range(60):
            ms = [mk(f"m{i}", caps=["coding"], tasks=["coding"]) for i in range(rng.choice([2, 3, 4]))]
            store = {m.model_id: [rec("cost", rng.choice([1e-5, 1e-4, 1e-3, 1e-2, 0.1]), mid=m.model_id)] for m in ms if rng.random() < 0.8}
            s = self.run_pool(ms, store, rng.choice([None, {"cost": 0.45}]))
            self.assertEqual(s.weight_margin is None, s.weight_stability is None, (s.weight_margin, s.weight_stability))


if __name__ == "__main__":
    unittest.main()
