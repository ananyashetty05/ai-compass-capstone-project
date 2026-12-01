"""Safety boundary for tests that touch persistence.

Database tests run only when TEST_DATABASE_URL points to an isolated Neon branch
or separate database.  They never inherit DATABASE_URL, which may be production.
"""
import os
from pathlib import Path

import pytest

from tests import db_safety

_test_database_url = os.environ.get("TEST_DATABASE_URL", "").strip()
if _test_database_url:                                   # checked BEFORE anything connects: these tests truncate tables
    _problem = db_safety.violation(_test_database_url, db_safety.protected_targets(Path(__file__).resolve().parents[1] / ".env"))
    if _problem:
        pytest.exit(f"Refusing to run database tests: {_problem}.", returncode=2)
os.environ["DATABASE_URL"] = _test_database_url
# Tests never inherit a developer's local catalogue switches either (explicit environment beats .env).
os.environ["CATALOG_PERSISTENCE_ENABLED"] = "false"
os.environ["CRON_SECRET"] = ""
os.environ["REGISTRY_EVIDENCE_BRIDGE_ENABLED"] = "false"
os.environ["APIMODELS_PERMISSION_CONFIRMED"] = "false"
os.environ["BENCHMARK_EVIDENCE_ENABLED"] = "false"       # tests that need the benchmark records switch it on themselves
HAS_ISOLATED_TEST_DATABASE = bool(_test_database_url)


# ── Pool source ───────────────────────────────────────────────────────────────────────────────────────────────────────
# Production default is the approved ecosystem pool (POOL_SOURCE=approved). The pre-existing suites exercise the legacy live-catalogue
# path, which stays available as POOL_SOURCE=live, so they run against it. Modules named test_approved_* run against the approved pool.
@pytest.fixture(autouse=True)
def _pool_source(request):
    from app.core.config import settings
    previous = settings.POOL_SOURCE
    settings.POOL_SOURCE = "approved" if "test_approved" in request.module.__name__ else "live"
    try:
        from app.services import registry_service
        registry_service.invalidate_cache()
    except Exception:
        pass
    yield
    settings.POOL_SOURCE = previous


# ── ER-PCR default objectives ────────────────────────────────────────────────────────────────────────────────────────────────────
# Since 2026-12-02 quality, reliability and risk rank by default (ErPcrPolicy.default_primary). The tests below were written for the earlier rule, "task fit alone
# ranks unless the user prioritises something", and they verify the decision MATHEMATICS under that rule, so they run with the standing objectives switched off.
# The new default has its own tests in tests/test_default_objectives.py.
LEGACY_FIT_FIRST = {
    "tests/test_aa_pricing.py::test_the_cheaper_model_is_suggested_when_cost_is_prioritised",
    "tests/test_aa_pricing.py::test_when_cost_is_not_prioritised_prices_are_shown_but_do_not_rank",
    "tests/test_aa_pricing.py::test_an_unpriced_rival_is_never_assumed_cheaper_or_free",
    "tests/test_approved_ecosystem.py::ConfidenceTests::test_components_and_formula",
    "tests/test_approved_er_pcr_corrections.py::EcosystemWeightStability::test_exact_tie_has_zero_margin_and_zero_stability",
    "tests/test_approved_er_pcr_corrections.py::EcosystemWeightStability::test_no_margin_means_no_stability_and_never_an_invented_one",
    "tests/test_approved_unified.py::ExactOrdering::test_a_documented_feature_difference_does_separate_products",
    "tests/test_approved_unified.py::ExactOrdering::test_products_that_tie_on_documented_evidence_are_reported_as_a_set_not_as_a_winner",
    "tests/test_er_pcr.py::Mathematics::test_primary_weights_sum_to_one_and_explicit_priorities_are_separated_from_defaults",
    "tests/test_er_pcr.py::Mathematics::test_unknown_is_not_credited_and_best_case_is_displayed_separately",
    "tests/test_er_pcr.py::Decisions::test_equal_evidence_is_reported_as_indistinguishable_with_alternatives",
    "tests/test_er_pcr.py::Decisions::test_feedback_only_separates_equal_evidence_and_is_declared_qualified",
    "tests/test_er_pcr.py::Decisions::test_verified_priority_with_a_clear_leader_is_recommended",
    "tests/test_er_pcr.py::Behaviour::test_conflicting_priorities_are_balanced_by_the_user_weights",
    "tests/test_er_pcr_corrective.py::RawCostLatencyRecords::test_latency_priority_follows_raw_seconds",
    "tests/test_er_pcr_corrective.py::RawCostLatencyRecords::test_ranking_follows_raw_cost_not_raw_numbers",
    "tests/test_er_pcr_corrective.py::LivePoolWeightStability::test_dominating_leader_has_no_margin_and_no_stability",
    "tests/test_er_pcr_corrective.py::LivePoolWeightStability::test_exact_tie_reports_zero_margin_and_zero_stability",
    "tests/test_er_pcr_corrective.py::LivePoolWeightStability::test_fit_only_has_no_margin_and_no_stability",
    "tests/test_er_pcr_rival_bound.py::RivalBoundRule::test_all_rivals_verified_still_recommends",
    "tests/test_er_pcr_rival_bound.py::RivalBoundRule::test_no_stated_priority_means_no_rival_bound",
    "tests/test_er_pcr_rival_bound.py::RivalBoundRule::test_unverified_rival_prevents_a_verified_recommendation",
    "tests/test_er_pcr_rival_bound.py::ExplicitPriorities::test_inferred_adjustments_never_add_primary_objectives",
    "tests/test_er_pcr_rival_bound.py::ExplicitPriorities::test_pipeline_threads_the_flag",
    "tests/test_er_pcr_rival_bound.py::ExplicitPriorities::test_untouched_saved_profile_adds_no_primary_objective",
    "tests/test_er_pcr_weight_margin_tie.py::H5Case::test_a_weakly_dominated_rival_with_a_heavily_weighted_lead_stays_recommended",
    "tests/test_er_pcr_weight_margin_tie.py::H5Case::test_h5_is_now_qualified_with_the_tie_margin",
    "tests/test_er_pcr_weight_margin_tie.py::H5Case::test_strict_lead_everywhere_still_has_no_margin_and_is_recommended",
    "tests/test_evidence_pipeline.py::EveryMetricMissing::test_nothing_is_invented_and_no_recommendation_is_verified",
    "tests/test_evidence_pipeline.py::Normalisation::test_constant_values_give_equal_utilities_and_an_honest_tie",
    "tests/test_evidence_pipeline.py::PartialEvidence::test_rival_upper_bound_rule_is_switchable_and_only_affects_the_status",
    "tests/test_evidence_pipeline.py::PartialEvidence::test_score_credits_only_rankable_primary_objectives_and_bound_adds_the_rest",
    "tests/test_evidence_pipeline.py::AllInsufficient::test_a_conclusive_recommendation_is_withheld",
    "tests/test_metric_sources.py::test_changing_one_eligible_value_changes_the_score_by_exactly_its_weight",
    "tests/test_metric_sources.py::test_ineligible_or_missing_evidence_changes_no_score",
    "tests/test_model_metrics.py::test_equal_candidates_share_a_position_and_say_the_order_is_not_a_preference",
    "tests/test_model_metrics.py::test_without_a_latency_priority_the_order_ignores_speed_entirely",
    "tests/test_registry_pipeline.py::test_registry_variants_reach_er_pcr_and_ties_are_reported_as_ties",
    "tests/test_task_eval.py::test_default_weights_keep_the_tie_because_quality_was_not_prioritised",
    "tests/test_taxonomy_and_access.py::CategorisationTests::test_rag_query_recommends_embedding_models_only",
}


@pytest.fixture(autouse=True)
def _legacy_fit_first(request):
    if request.node.nodeid not in LEGACY_FIT_FIRST:
        yield
        return
    from app.services.routing_engine.policy import POLICY
    old = POLICY.default_primary
    object.__setattr__(POLICY, "default_primary", ())
    try:
        yield
    finally:
        object.__setattr__(POLICY, "default_primary", old)
