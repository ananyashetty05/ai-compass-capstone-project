"""Typed data structures shared by every stage of the Route Query engine.

Python 3.9 compatibility: pydantic evaluates annotations at runtime, so these
models use ``typing.Optional/List/Dict`` rather than ``X | None``.
"""
from typing import Any, Dict, List, Optional
from dataclasses import asdict

from pydantic import BaseModel, Field

from app.services.routing_engine.policy import POLICY

ENGINE_VERSION = "2.1.0"
SCORING_VERSION = "3.1.0"


# ── Query understanding ──────────────────────────────────────────────────────

class Requirement(BaseModel):
    kind: str
    value: str
    origin: str = Field(description="explicit (stated by the user) | inferred (derived by the analyzer)")
    evidence: str = Field(default="", description="Describes what triggered it; never contains raw sensitive text")


class Intent(BaseModel):
    name: str
    score: float = Field(ge=0.0, le=1.0)
    registry_tags: List[str] = []


class Ambiguity(BaseModel):
    kind: str
    message: str
    severity: str = Field(description="minor | major")
    clarifying_question: Optional[str] = None


class RiskIndicator(BaseModel):
    category: str
    level: str = Field(description="low | moderate | high")
    count: int = 1
    note: str = ""


class RiskAssessment(BaseModel):
    sensitivity: str = Field(default="none", description="none | low | moderate | high")
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    indicators: List[RiskIndicator] = []
    contains_credentials: bool = False
    recommends_strict_privacy: bool = False
    execution_blocked: bool = False
    execution_block_reason: Optional[str] = None


class ComplexityAssessment(BaseModel):
    score: float = Field(ge=0.0, le=1.0)
    category: str = Field(description="simple | moderate | complex | highly_complex")
    components: Dict[str, float] = {}
    weights: Dict[str, float] = {}
    methodology: str = ""
    adjustments: List[str] = Field(default=[], description="Explicit floor rules that raised the band above the weighted score, with their evidence")


class TokenEstimate(BaseModel):
    input_tokens: int
    output_tokens: int
    method: str
    exact: bool = False
    output_basis: str = ""

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


class AudienceAssessment(BaseModel):
    """Whether the user wants an answer (conversational) or a model to build with (developer).

    Produced by deterministic lexical rules (``audience.py``); ``signals`` lists exactly which rules fired.
    """
    kind: str = Field(default="conversational", description="conversational | developer")
    category: str = Field(default="conversational", description="Recommendation pool selected before ranking: conversational | developer_api")
    ambiguous: bool = Field(default=False, description="True when the query could mean either audience; the conversational pool is used and one clarification is offered")
    clarifying_question: Optional[str] = None
    signals: List[str] = []
    required_model_types: List[str] = []
    prefers_free: bool = False
    requires_open_weights: bool = False
    method: str = "lexical_rules_v1"


class CategoryResolution(BaseModel):
    """The ONE ecosystem category a query is routed into, decided before any model is ranked."""
    category: str = Field(description="conversational | image | video | music_voice | document_design | api_models | coding")
    label: str = ""
    scores: Dict[str, float] = {}
    signals: List[str] = Field(default=[], description="Names of the lexical rules that fired for the winning category")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0, description="Strength of the winning evidence x margin over the runner-up; a heuristic, not a probability")
    runner_up: Optional[str] = None
    runner_up_score: float = 0.0
    ambiguous: bool = False
    required_subtype: Optional[str] = Field(default=None, description="music | voice: a hard requirement inside the music_voice category")
    features: List[Dict[str, Any]] = Field(default=[], description="Features the query asks for: [{feature, accepts:[strength tags]}]")
    unsatisfiable_features: List[str] = Field(default=[], description="Requested features that NO product in the resolved category documents; they cannot separate products, so they are left out of the fit score")
    reason: str = ""
    required_features: List[str] = Field(default=[], description="Features that define the artefact the user asked for (e.g. slides for a presentation). A product that documents none of them is not a candidate, however well it fits otherwise")
    hint_conflict: Optional[str] = Field(default=None, description="Category the wording clearly points to when it differs from the category the user selected")
    method: str = "category_lexical_rules_v2"


class CapabilityRequirement(BaseModel):
    """What a candidate must verifiably do. Built by routing_engine/requirements.py; used only for registry-backed discovery."""
    applicable: bool = True
    capabilities: List[str] = []
    input_modalities: List[str] = []
    output_modalities: List[str] = []
    input_languages: List[str] = []
    output_languages: List[str] = []
    mentioned_languages: List[str] = []
    specialised: bool = False
    signals: List[str] = []
    reason: str = ""


class QueryProfileV2(BaseModel):
    """Canonical profile passed through filtering, scoring, execution and explanation.

    ``original_query`` is the analysed text. It is kept in the in-memory profile
    for the response but is never written to routing history.
    """

    capability_requirement: Optional[CapabilityRequirement] = None
    version: str = ENGINE_VERSION
    original_query: str
    primary_intent: str
    secondary_intents: List[Intent] = []
    intents: List[Intent] = []
    task_type: str = Field(description="Legacy registry task category derived from the primary intent")
    task_tags: List[str] = Field(default=[], description="Registry capability/task tags that satisfy the primary intent")
    domain: str = "general"
    domain_confidence: float = 0.0
    complexity: ComplexityAssessment
    required_capabilities: List[str] = []
    required_modalities: List[str] = ["text"]
    tokens: TokenEstimate
    reasoning_requirement: str = "light"
    structured_output: Optional[str] = None
    explicit_requirements: List[Requirement] = []
    inferred_requirements: List[Requirement] = []
    ambiguities: List[Ambiguity] = []
    needs_clarification: bool = False
    audience: AudienceAssessment = Field(default_factory=AudienceAssessment)
    category: Optional[CategoryResolution] = Field(default=None, description="Ecosystem category the query is routed into (approved pool)")
    risk: RiskAssessment
    confidence: Dict[str, float] = {}
    user_hint_applied: Optional[str] = None
    analysis_method: str = "lexical_rule_engine_v2"
    category_votes: Optional[Dict[str, Any]] = Field(default=None, description="How the category was decided: each voter's pick (rules, learned classifier, semantic layer), their agreement and the calibrated combined probability")
    normalized_query: Optional[str] = Field(default=None, description="The text actually analysed when spelling was corrected; null when the query was analysed as typed")
    keywords: List[str] = Field(default=[], description="Words and phrases in the query that triggered the detected intents, category and features")
    entities: List[Dict[str, str]] = Field(default=[], description="Named things found in the query: languages, formats, instruments, quantities ({type, value})")
    output_modality: List[str] = Field(default=[], description="What the user wants produced (text, image, video, audio, presentation, design, code)")
    classification_method: str = "hybrid_rules: explicit hint > phrase rules > category signals > clarification"
    classification_confidence: float = Field(default=0.0, ge=0.0, le=1.0, description="Heuristic confidence in the primary intent: rule-score margin, lowered when the request is ambiguous. Not a calibrated probability")
    notes: List[str] = []


# ── Prompt optimisation ──────────────────────────────────────────────────────

class OptimizationChange(BaseModel):
    kind: str
    description: str


class PromptQuality(BaseModel):
    clarity: float
    specificity: float
    structure: float
    constraint_coverage: float
    ambiguity: float = Field(description="Higher means more ambiguous")
    overall: float
    score: float = Field(default=0.0, description="Rubric score 0-100: the weighted share of applicable prompt-quality criteria the text satisfies")
    method: str = "heuristic_indicator_not_validated_against_answer_quality"


class OptimizationResult(BaseModel):
    original_prompt: str
    optimized_prompt: str
    mode: str
    applied: bool
    changes: List[OptimizationChange] = []
    preserved_constraints: List[str] = []
    ambiguities: List[Ambiguity] = []
    warnings: List[str] = []
    intent_preserved: bool = True
    preservation_checks: Dict[str, bool] = {}
    quality_before: Optional[PromptQuality] = None
    quality_after: Optional[PromptQuality] = None
    isolated_untrusted_blocks: int = 0
    model_adaptation: List[str] = []
    method: str = "task_aware_prompt_optimizer_v3"
    options: Dict[str, bool] = {}
    family: str = "qa"
    family_label: str = "Question"
    detected: List[Dict[str, str]] = Field(default=[], description="What the prompt already states (audience, tone, length, format, style ...), read from the user's own words")
    missing_details: List[Dict[str, Any]] = Field(default=[], description="Details only the user can supply, each with a fill-in line; never invented by the optimizer")
    rubric: List[Dict[str, Any]] = Field(default=[], description="Per-criterion pass/fail for the original and the optimized prompt, scored by the same function")
    score_before: float = 0.0
    score_after: float = 0.0
    score_potential: float = Field(default=0.0, description="Ceiling for this prompt: the score if the user also supplied every missing detail")
    tokens_before: int = 0
    tokens_after: int = 0


# ── Preferences ──────────────────────────────────────────────────────────────

class WeightAdjustment(BaseModel):
    dimension: str
    factor: float
    reason: str
    origin: str = Field(default="explicit", description="explicit (the user asked) | inferred (derived from the query's difficulty or sensitivity)")


class HardConstraint(BaseModel):
    kind: str
    value: Any
    source: str = Field(description="application | request | user_profile")


class ResolvedPreferences(BaseModel):
    weights: Dict[str, float]
    base_weights: Dict[str, float]
    weight_source: str = Field(description="request_override | saved_profile | system_default")
    base_is_explicit: bool = Field(default=True, description="True when the base weights are priorities the user deliberately set (request override, or a saved profile the user customised). Untouched or group-default profiles are False and add no primary objective")
    adjustments: List[WeightAdjustment] = []
    hard_constraints: List[HardConstraint] = []
    preferred_providers: List[str] = []
    excluded_providers: List[str] = []
    excluded_model_ids: List[str] = []
    familiarity: Optional[str] = Field(default=None, description="Level the user chose (None = not chosen). Orders exact ties only")
    defaults_applied: List[str] = []
    warnings: List[str] = []
    precedence: List[str] = [
        "application security and safety constraints",
        "request-level hard constraints",
        "user-level hard restrictions",
        "request weight overrides, then saved user weights",
        "system defaults",
    ]


# ── Candidates, filtering, scoring ──────────────────────────────────────────

class ExclusionRecord(BaseModel):
    model_id: str
    model_name: Optional[str] = None
    provider: Optional[str] = None
    code: str
    requirement: str
    reason: str
    evidence: Dict[str, Any] = {}
    permanence: str = Field(default="unknown", description="permanent | temporary | unknown")
    stage: str = "hard_constraint_filtering"


class MetricEvidence(BaseModel):
    """One objective input for one candidate, with its provenance."""
    dimension: str
    raw_value: Optional[float] = None
    unit: str = ""
    provenance: str = "unavailable"
    confidence: float = 0.0
    missing: bool = True
    note: str = ""
    tier: str = Field(default="unknown", description="measured | documented | estimate | unverified_estimate | unknown")
    used_in_ranking: bool = Field(default=False, description="True only when this value may rank candidates for THIS request (rankable evidence on an objective that ranks)")
    freshness: str = Field(default="n/a", description="fresh | stale | undated | n/a")
    source: Optional[str] = None
    date: Optional[str] = None
    sample_size: Optional[int] = None
    status: str = Field(default="unknown", description="measured | documented | estimated | unverified | unknown | stale | conflicting | invalid")
    utility: Optional[float] = Field(default=None, description="Normalised utility (0-1, higher is better). Null unless the evidence is rankable; never filled in")
    method: Optional[str] = None
    url: Optional[str] = None
    scope: Optional[str] = None


class CandidateScore(BaseModel):
    model_id: str
    model_name: str
    provider: str
    entry_type: str
    executable: bool
    eligible: bool = True
    utilities: Dict[str, Optional[float]] = {}
    references: List[Dict[str, Any]] = Field(default_factory=list, description="Real published figures about this model that do not rank it, each with its source and the reason")
    contributions: Dict[str, float] = {}
    evidence: Dict[str, MetricEvidence] = {}
    missing_dimensions: List[str] = []
    confidence: float = 0.0
    utility: float = 0.0
    robust_score: float = 0.0
    rank: int = 0
    pareto_optimal: bool = False
    dominated_by: List[str] = []
    estimated_cost_usd: Optional[float] = None
    learning_adjustment: float = 0.0
    task_fit: float = 0.0
    familiarity_rank: int = 0        # 0 = listed first among exact ties for the chosen familiarity level
    preferred_provider: bool = False
    metadata_status: str = "unknown"
    # Execution access is reported beside suitability and never feeds the score. A candidate is always recommendation-eligible
    # (it passed the hard constraints); whether it can run right now is a separate fact set after ranking.
    recommendation_eligible: bool = True
    execution_ready: bool = False
    execution_status: Optional[str] = Field(default=None, description="ready | credential_not_configured | no_adapter | provider_disabled | open_at_destination")
    # Category and access route (derived from verified catalogue fields; shown beside suitability, never part of the score).
    model_category: Optional[str] = Field(default=None, description="conversational | developer_api | unclassified")
    access_type: Optional[str] = None
    pricing_category: Optional[str] = Field(default=None, description="completely_free | free_tier_limited | pay_as_you_go | paid_subscription | self_hosted_open_weight | unknown")
    free_tier_available: Optional[bool] = None
    # Approved-ecosystem comparison (None for legacy pool rows)
    ecosystem_category: Optional[str] = None
    category_role: Optional[str] = Field(default=None, description="primary | secondary: how this product relates to the resolved category")
    feature_coverage: Optional[float] = None
    matched_features: List[str] = []
    unmet_features: List[str] = []
    fit_breakdown: Dict[str, float] = Field(default={}, description="Components of the preference-alignment utility: feature_fit, intent_fit, category_fit")
    external_url: Optional[str] = None
    strengths: List[str] = []
    editorial_order: int = Field(default=0, description="Position in the approved list; the last deterministic tie-break when no query feature separates two products")
    score_upper: Optional[float] = Field(default=None, description="Best case: the score if every ranking objective without rankable evidence were perfect (display only)")
    evidence_gaps: List[str] = Field(default=[], description="Ranking objectives for which this candidate has no rankable evidence")
    score_weights: Dict[str, float] = Field(default={}, exclude=True, description="Objective weights this row was ranked with (for exact weight-margin analysis)")
    adjusted_values: Dict[str, float] = Field(default={}, exclude=True, description="Confidence-adjusted value per objective used in the robust score")
    score_exact: Optional[float] = Field(default=None, exclude=True, description="Unrounded credited score S (decision rules compare this, not the 12-dp display value)")
    score_upper_exact: Optional[float] = Field(default=None, exclude=True, description="Unrounded best-case score U (rival optimistic-bound rule)")


class NormalizationDetails(BaseModel):
    cost_basis: str
    cost_method: str
    latency_basis: str
    ranges: Dict[str, Dict[str, Optional[float]]] = {}
    uncertainty_penalty: float
    missing_policy: str
    notes: List[str] = []


class ScoringConfig(BaseModel):
    version: str = SCORING_VERSION
    uncertainty_penalty: float = 0.0     # no penalty exists: an unverified value is not ranked at all, an unknown one is not credited
    missing_policy: str = "credit_evidenced_only"
    near_tie_margin: float = 0.005      # DISPLAY ONLY: score gaps below this are reported as comparable; the order itself is always exact
    safe_weight_shift: float = 0.10
    policy: Dict[str, Any] = Field(default_factory=lambda: asdict(POLICY), description="The exact policy configuration this decision used")     # weight stability = share of this total-variation re-weighting the winner survives (exact, worst direction)


class Selection(BaseModel):
    selected_model_id: Optional[str] = None
    runner_up_ids: List[str] = []
    status: str = "selected"
    tie_break_applied: Optional[str] = None
    score_margin: Optional[float] = None
    weight_stability: Optional[float] = None
    decision_status: str = Field(default="recommended", description="recommended | qualified | indistinguishable | insufficient_evidence | needs_clarification | no_eligible_candidates")
    decision_reason: str = ""
    alternative_ids: List[str] = Field(default=[], description="Candidates that cannot be separated from the selected one on the evidence that may rank them")
    evidence_gaps: List[str] = Field(default=[], description="Ranking objectives the selected candidate has no rankable evidence for")
    not_ranked: List[Dict[str, str]] = Field(default=[], description="Objectives shown but not used to rank, with the reason")
    weight_margin: Optional[float] = Field(default=None, description="Smallest share of weight (total variation, 0-1) that would have to move between objectives for the runner-up or any rival to tie the winner; None when no re-weighting can")
    weight_margin_rival: Optional[str] = None
    confidence_level: str = "low"
    confidence_value: float = 0.0
    confidence_formula: str = ""
    confidence_components: Dict[str, float] = Field(default={}, description="Inputs of the selection-confidence formula (all derived from the ranking, never from a model answer)")
    caveats: List[str] = []


class ConfidenceComponent(BaseModel):
    name: str
    value: Optional[float] = Field(default=None, description="0-1 where applicable; None when it does not exist (never a made-up number)")
    kind: str = Field(description="heuristic_estimate | deterministic | not_applicable")
    calibrated: bool = False
    basis: str = ""
    detail: Dict[str, Any] = {}


class ConfidenceReport(BaseModel):
    components: List[ConfidenceComponent] = []
    combined: Optional[float] = None
    combined_note: str = ""
    calibration: Dict[str, Any] = {}


class StageRecord(BaseModel):
    name: str
    label: str
    status: str = Field(description="completed | skipped | failed | not_run")
    duration_ms: float = 0.0
    detail: str = ""


class DecisionExplanation(BaseModel):
    summary: str
    why_selected: List[str] = []
    why_alternatives_ranked_lower: List[Dict[str, Any]] = []
    hard_constraints_applied: List[str] = []
    influential_objectives: List[Dict[str, Any]] = []
    unavailable_data: List[str] = []
    tradeoffs: List[str] = []
    confidence_statement: str = ""
    facts: List[Dict[str, Any]] = Field(default=[], description="The structured facts every sentence above was generated from")


# ── Execution & evaluation ──────────────────────────────────────────────────

class ExecutionPolicy(BaseModel):
    max_attempts: int = Field(default=3, ge=1, le=6)
    max_retries_per_model: int = Field(default=1, ge=0, le=3)
    max_escalation_depth: int = Field(default=2, ge=0, le=4)
    budget_usd: Optional[float] = Field(default=None, gt=0)
    deadline_seconds: float = Field(default=90.0, gt=0, le=600)
    base_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 8.0
    max_output_tokens: int = Field(default=1024, ge=16, le=8192)


class AttemptRecord(BaseModel):
    attempt: int
    model_id: str
    provider: str
    outcome: str
    error_kind: Optional[str] = None
    retryable: Optional[bool] = None
    latency_ms: Optional[float] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    note: str = ""


class EvaluationCheck(BaseModel):
    name: str
    passed: bool
    detail: str = ""


class EvaluationDecision(BaseModel):
    """Explicit Accept / Verify / Escalate outcome and the rule that produced it."""
    action: str = Field(description="accept | verify | escalate | none")
    rule: str = ""
    reason: str = ""
    failed_checks: List[str] = []
    pending_checks: List[str] = []


class EvaluationOutcome(BaseModel):
    status: str = Field(description="not_requested | skipped | unavailable | not_configured | completed")
    method: str = "none"
    accepted: Optional[bool] = None
    decision: Optional[EvaluationDecision] = None
    confidence: Dict[str, Any] = Field(default_factory=dict, description="model_reported / evaluator_estimated / calibrated, each with its source or 'unavailable'")
    checks_not_run: List[Dict[str, str]] = Field(default=[], description="Checks that were NOT performed and why; never presented as passed")
    checks: List[EvaluationCheck] = []
    heuristic_scores: Dict[str, float] = {}
    judge_model: Optional[str] = None
    notes: List[str] = []


class EscalationEvent(BaseModel):
    sequence: int
    from_model_id: str
    to_model_id: Optional[str] = None
    trigger: str
    detail: str = ""
    original_response: str = Field(default="discarded", description="discarded | retained_as_fallback")
    outcome: str = ""


class ExecutionOutcome(BaseModel):
    status: str = Field(description="not_requested | blocked | succeeded | failed | budget_exhausted")
    mode: str = "recommend"
    final_model_id: Optional[str] = None
    final_model_name: Optional[str] = None
    response_text: Optional[str] = None
    attempts: List[AttemptRecord] = []
    escalated: bool = False
    escalation_reason: Optional[str] = None
    escalation_events: List[EscalationEvent] = []
    total_cost_usd: Optional[float] = None
    total_latency_ms: Optional[float] = None
    blocked_reason: Optional[str] = None
    prompt_sent_source: Optional[str] = Field(default=None, description="original | optimized")
    notes: List[str] = []
