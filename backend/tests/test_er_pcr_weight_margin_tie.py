"""F-2 (approved tie interpretation): the weight margin is the smallest total-variation shift at which a rival TIES or overtakes the leader.
    margin = min { TV(w, w') : sum_d w'_d (a_d - b_d) <= 0 }   (0 if already <= 0; None only if a_d > b_d for every objective)
Expected values are hand-computed from that definition; the grid check below is an independent brute force. In-memory fixtures only."""
import os
os.environ.setdefault("JWT_SECRET", "unit-test-only-secret-do-not-use-in-production")

import random
import unittest
from datetime import date

from app.data.evidence_records import RECORDS
from app.services.routing_engine import scoring
from app.services.routing_engine.evidence import EvidenceRecord, T3
from app.services.routing_engine.robustness import min_weight_margin, weight_margin
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 11, 26)


class TieOrOvertakeMargin(unittest.TestCase):
    def test_rival_ties_on_some_objectives_and_never_strictly_leads(self):
        w = {"fit": .55, "quality": .375, "cost": .075}
        top, riv = {"fit": 1.0, "quality": .8, "cost": .9}, {"fit": 1.0, "quality": .8, "cost": .1}      # delta = (0, 0, .8)
        self.assertAlmostEqual(weight_margin(top, riv, w), .075, places=12)                              # all weight moves from cost onto the tied objectives
        w = {"fit": .5, "quality": .3, "cost": .2}
        top, riv = {"fit": .7, "quality": .5, "cost": .9}, {"fit": .7, "quality": .3, "cost": .5}        # delta = (0, .2, .4)
        self.assertAlmostEqual(weight_margin(top, riv, w), .5, places=12)                                # quality and cost weight (.3 + .2) moves onto fit

    def test_rival_that_strictly_leads_on_one_objective_is_unchanged(self):
        w = {"fit": .55, "cost": .45}
        top, riv = {"fit": 1.0, "cost": .8}, {"fit": .6, "cost": 1.0}
        self.assertAlmostEqual(weight_margin(top, riv, w), (.55 * .4 - .45 * .2) / .6, places=12)        # .13 / .6
        w = {"fit": .55, "quality": .3, "cost": .15}                                                     # three objectives, one rival lead
        top, riv = {"fit": 1.0, "quality": .9, "cost": .2}, {"fit": .4, "quality": .5, "cost": .9}
        gap = .55 * .6 + .3 * .4 + .15 * -.7                                                             # .345; weight moves from fit (gain 1.3 per unit) into cost
        self.assertAlmostEqual(weight_margin(top, riv, w), gap / 1.3, places=12)

    def test_leader_strictly_ahead_on_every_objective_has_no_margin(self):
        w = {"fit": .55, "cost": .45}
        self.assertIsNone(weight_margin({"fit": 1.0, "cost": .9}, {"fit": .5, "cost": .1}, w))
        self.assertIsNone(weight_margin({"fit": .001, "cost": .002}, {"fit": 0.0, "cost": 0.0}, w))

    def test_exact_tie_or_rival_ahead_at_current_weights_is_zero(self):
        w = {"fit": .55, "cost": .45}
        self.assertEqual(weight_margin({"fit": .7, "cost": .5}, {"fit": .7, "cost": .5}, w), 0.0)
        self.assertEqual(weight_margin({"fit": .5, "cost": .5}, {"fit": .9, "cost": .9}, w), 0.0)

    def test_minimum_over_rivals_uses_the_tie_definition(self):
        w = {"fit": .55, "quality": .375, "cost": .075}
        top = {"fit": 1.0, "quality": .8, "cost": .9}
        order = [("top", top), ("weak", {"fit": 1.0, "quality": .8, "cost": .1}), ("strict", {"fit": .2, "quality": .1, "cost": .0})]
        m, who = min_weight_margin(order, w)
        self.assertAlmostEqual(m, .075, places=12)
        self.assertEqual(who, "weak")

    def test_matches_a_grid_brute_force_on_two_objectives_including_ties(self):
        rng = random.Random(5)
        checked = 0
        for _ in range(300):
            w0 = round(rng.uniform(.05, .95), 3)
            w = {"a": w0, "b": 1 - w0}
            top = {d: round(rng.random(), 1) for d in w}
            riv = {d: round(rng.random(), 1) for d in w}                                                   # one decimal: ties on one objective are common
            got = weight_margin(top, riv, w)
            best = None
            for k in range(0, 10001):                                                                       # w'_a from 0 to 1 in 1e-4 steps
                wa = k / 10000.0
                if (wa * (top["a"] - riv["a"]) + (1 - wa) * (top["b"] - riv["b"])) <= 1e-12:
                    tv = abs(wa - w0)
                    best = tv if best is None else min(best, tv)
            if best is None:
                self.assertIsNone(got, (w, top, riv))
            else:
                self.assertIsNotNone(got, (w, top, riv))
                self.assertAlmostEqual(got, best, delta=2e-4, msg=(w, top, riv))
                checked += 1
        self.assertGreater(checked, 100)


def rec(model_id, metric, v):
    if metric == "cost":
        v = 10 ** (-5 + 4 * (1 - v))                 # intended utility -> raw USD/request through the frozen anchors
    return EvidenceRecord(metric=metric, value=v, unit="raw", source="synthetic fixture", tier=T3, model_id=model_id, date="2026-11-20", method="fixture")


class H5Case(unittest.TestCase):
    """The F-2 case: the leader's only strict lead is on a lightly weighted objective; the rival ties on the others."""
    Q = "Write a Python function that sorts a list."

    def decide(self, cost_a, cost_b):
        a, b = mk("wa", caps=["coding"], tasks=["coding"]), mk("wb", caps=["coding"], tasks=["coding"])
        p = profile(self.Q)
        pr = prefs(p, weight_overrides={"quality": 10, "cost": 2})
        store = {"wa": [rec("wa", "quality", .8), rec("wa", "cost", cost_a)], "wb": [rec("wb", "quality", .8), rec("wb", "cost", cost_b)]}
        rows, _ = scoring.score_candidates([a, b], p, pr, evidence_store=store, today=TODAY)
        return rows, scoring.select(rows, pr, p)

    def test_h5_is_now_qualified_with_the_tie_margin(self):
        rows, s = self.decide(.9, .1)
        w_cost = .45 * 2 / (10 + 2)                                                                          # 0.075: the explicit weights are 10 : 2
        self.assertAlmostEqual(rows[0].score_weights["cost"], w_cost, places=9)
        self.assertEqual(rows[0].model_id, "wa")
        self.assertAlmostEqual(s.weight_margin, w_cost, places=4)
        self.assertAlmostEqual(s.weight_stability, round(w_cost / .10, 3), places=3)
        self.assertEqual(s.decision_status, "qualified")
        self.assertIn("wb", s.alternative_ids)

    def test_a_weakly_dominated_rival_with_a_heavily_weighted_lead_stays_recommended(self):
        a, b = mk("wa", caps=["coding"], tasks=["coding"]), mk("wb", caps=["coding"], tasks=["coding"])
        p = profile(self.Q)
        pr = prefs(p, weight_overrides={"cost": 0.45})                                                       # w_cost = .45 >= .10
        store = {"wa": [rec("wa", "cost", .9)], "wb": [rec("wb", "cost", .1)]}
        rows, _ = scoring.score_candidates([a, b], p, pr, evidence_store=store, today=TODAY)
        s = scoring.select(rows, pr, p)
        self.assertAlmostEqual(s.weight_margin, .45, places=4)
        self.assertEqual((s.weight_stability, s.decision_status), (1.0, "recommended"))

    def test_strict_lead_everywhere_still_has_no_margin_and_is_recommended(self):
        a, b = mk("wa", caps=["coding"], tasks=["coding"]), mk("wb", caps=["translation"], tasks=["translation"])
        p = profile(self.Q)
        pr = prefs(p, weight_overrides={"cost": 0.45})
        store = {"wa": [rec("wa", "cost", .9)], "wb": [rec("wb", "cost", .1)]}
        rows, _ = scoring.score_candidates([a, b], p, pr, evidence_store=store, today=TODAY)
        s = scoring.select(rows, pr, p)
        self.assertEqual((s.weight_margin, s.weight_stability, s.decision_status), (None, None, "recommended"))

    def test_evidence_store_untouched(self):
        self.assertEqual(RECORDS, {})


if __name__ == "__main__":
    unittest.main()
