"""The standing objectives: since 2026-12-02 quality (task success, instruction following), reliability (operational success) and risk (safety) rank with task fit
by default, so every approved metric counts in the score. Cost and latency still rank only when the user prioritises them. Capability support and context window
count through task fit and eligibility. The equations, normalisation, tiers, freshness and decision rules are unchanged."""
import unittest
from datetime import date

from app.services.routing_engine import decision, scoring
from app.services.routing_engine.evidence import T1, EvidenceRecord
from app.services.routing_engine.policy import FIT, POLICY
from app.services.routing_engine.preferences import DEFAULT_WEIGHTS
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 12, 3)


def rec(model, metric, value, **kw):
    return EvidenceRecord(metric=metric, value=value, unit="u", source="s", tier=T1, model_id=model, date="2026-12-01", method="m", rationale="r", **kw)


class DefaultObjectives(unittest.TestCase):
    def test_without_any_stated_priority_quality_reliability_and_risk_share_the_non_fit_weight(self):
        w = decision.primary_weights(dict(DEFAULT_WEIGHTS), [], POLICY)
        self.assertEqual(set(w), {FIT, "quality", "reliability", "risk"})
        self.assertAlmostEqual(sum(w.values()), 1.0)
        self.assertAlmostEqual(w[FIT], 0.55)
        self.assertAlmostEqual(w["quality"], 0.45 * 0.30 / 0.60)               # shares follow the system's default weights: 0.30, 0.20, 0.10
        self.assertAlmostEqual(w["reliability"], 0.45 * 0.20 / 0.60)
        self.assertAlmostEqual(w["risk"], 0.45 * 0.10 / 0.60)
        self.assertNotIn("cost", w)
        self.assertNotIn("latency", w)

    def test_cost_and_latency_join_only_when_the_user_prioritises_them(self):
        explicit, prioritised = decision.explicit_weights({"cost": 0.5, "quality": 0.2, "latency": 0.1, "reliability": 0.1, "risk": 0.05, "preference_alignment": 0.05}, [], DEFAULT_WEIGHTS)
        w = decision.primary_weights(explicit, prioritised, POLICY)
        self.assertIn("cost", w)
        self.assertNotIn("latency", w)
        self.assertAlmostEqual(sum(w.values()), 1.0)

    def test_every_standing_metric_changes_the_score_by_exactly_its_weight(self):
        p = profile("Summarise this article in three bullet points.")
        pr = prefs(p)
        base = {"quality": 0.5, "reliability": 0.5, "risk": 0.2}              # risk is EXPOSURE: utility 0.8
        def score(**over):
            store = {"m": [rec("m", "quality", over.get("quality", base["quality"]), scope=p.task_type), rec("m", "reliability", over.get("reliability", base["reliability"])),
                           rec("m", "risk", over.get("risk", base["risk"]))]}
            return scoring.score_candidates([mk("m", q=None, rel=None, risk=None)], p, pr, evidence_store=store, today=TODAY)[0][0]
        s0 = score()
        w = decision.primary_weights(dict(DEFAULT_WEIGHTS), [], POLICY)
        self.assertAlmostEqual(score(quality=0.9).robust_score - s0.robust_score, w["quality"] * 0.4, places=9)
        self.assertAlmostEqual(score(reliability=0.9).robust_score - s0.robust_score, w["reliability"] * 0.4, places=9)
        self.assertAlmostEqual(score(risk=0.0).robust_score - s0.robust_score, w["risk"] * 0.2, places=9)         # less exposure, more suitable

    def test_missing_evidence_is_not_credited_and_is_reported_as_a_gap(self):
        p = profile("Summarise this article in three bullet points.")
        none = scoring.score_candidates([mk("bare", q=None, rel=None, risk=None)], p, prefs(p), evidence_store={}, today=TODAY)[0][0]
        self.assertEqual(set(none.evidence_gaps), {"quality", "reliability", "risk"})
        self.assertAlmostEqual(none.score_upper - none.robust_score, 0.45)


if __name__ == "__main__":
    unittest.main()
