"""Route Query pipeline orchestrator: one function, staged, every stage timed and reported honestly."""
import time
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.model import ModelMetadata
from app.services import access_category
from app.services.model_intel import bridge as registry_bridge
from app.services.routing_engine import access as access_mod, confidence as confidence_mod, counterfactual, explain, provenance as provenance_mod, filtering, observed as observed_mod, optimizer, preferences, scoring, understanding
from app.services.routing_engine import execution as execution_mod
from app.services.routing_engine.cells import objective_cells
from app.services.routing_engine import familiarity as familiarity_mod
from app.services.routing_engine import registry_discovery, requirements as requirements_mod
from app.services.task_eval import evidence as task_evidence_mod
from app.core.config import settings
from app.services.routing_engine.types import (
    CandidateScore, ConfidenceReport, DecisionExplanation, ENGINE_VERSION, EvaluationOutcome, ExclusionRecord, ExecutionOutcome, ExecutionPolicy,
    NormalizationDetails, OptimizationResult, QueryProfileV2, ResolvedPreferences, SCORING_VERSION, ScoringConfig, Selection, StageRecord,
)

MODES = ("recommend", "execute")


class PipelineRequest(BaseModel):
    query: str
    task_type_hint: Optional[str] = None
    mode: str = "recommend"
    optimization_mode: str = "standard"
    optimization_options: Optional[Dict[str, bool]] = None
    optimized_prompt: Optional[str] = Field(default=None, description="User-reviewed/edited optimized prompt")
    submit_prompt: str = "optimized"
    max_cost: Optional[float] = None
    max_latency: Optional[float] = None
    min_quality: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Hard floor on task-specific quality evidence (0-1); unknown quality is unverifiable, not compliant")
    require_capabilities: Optional[List[str]] = None
    privacy_requirement: Optional[str] = None
    model_ids: Optional[List[str]] = None
    preferred_providers: Optional[List[str]] = None
    excluded_providers: Optional[List[str]] = None
    excluded_model_ids: Optional[List[str]] = None
    weight_overrides: Optional[Dict[str, float]] = None
    budget_usd: Optional[float] = None
    evaluate_response: bool = True
    max_input_price_per_million: Optional[float] = Field(default=None, ge=0.0, description="Hard limit on the published input price (USD per million tokens); an unpublished price cannot be verified, so it is excluded")
    max_output_price_per_million: Optional[float] = Field(default=None, ge=0.0, description="Hard limit on the published output price (USD per million tokens)")


class PipelineResult(BaseModel):
    version: str = ENGINE_VERSION
    scoring_version: str = SCORING_VERSION
    mode: str
    status: str
    profile: QueryProfileV2
    optimization: OptimizationResult
    preferences: ResolvedPreferences
    candidates: List[CandidateScore] = []
    exclusions: List[ExclusionRecord] = []
    normalization: Optional[NormalizationDetails] = None
    selection: Selection
    explanation: DecisionExplanation
    execution: ExecutionOutcome
    evaluation: EvaluationOutcome
    stages: List[StageRecord] = []
    candidate_pool: str = "api_models"
    no_candidate_guidance: Dict[str, Any] = {}
    access: Dict[str, Any] = Field(default={}, description="Execution access of the recommended model; independent of its suitability")
    counterfactuals: List[Dict[str, Any]] = Field(default=[], description="Scenarios computed by re-running filtering+scoring with one input changed")
    catalogue_summary: Dict[str, Any] = {}
    familiarity: Dict[str, Any] = {}
    provenance: Dict[str, Any] = Field(default={}, description="Fingerprint of every input that determines the decision; equal fingerprints give equal rankings")
    confidence_report: Optional[ConfidenceReport] = None
    executable_alternative: Optional[Dict[str, Any]] = Field(default=None, description="Best-ranked candidate that can run right now, when the best match cannot")
    prompt_used: str = ""
    prompt_used_source: str = "original"
    scoring_config: Optional[ScoringConfig] = None
    routing_latency_ms: float = 0.0
    model_lookup: Dict[str, Any] = Field(default={}, exclude=True)


class _Timer:
    def __init__(self, stages: List[StageRecord]):
        self.stages = stages

    def run(self, name: str, label: str, fn: Callable[[], Any], detail: Callable[[Any], str] = lambda _r: ""):
        t0 = time.perf_counter()
        try:
            out = fn()
        except Exception:
            self.stages.append(StageRecord(name=name, label=label, status="failed", duration_ms=round((time.perf_counter() - t0) * 1000, 2)))
            raise
        self.stages.append(StageRecord(name=name, label=label, status="completed", duration_ms=round((time.perf_counter() - t0) * 1000, 2), detail=detail(out)))
        return out

    def skip(self, name: str, label: str, why: str):
        self.stages.append(StageRecord(name=name, label=label, status="skipped", detail=why))


PRIVACY_DOC_MAX_AGE_DAYS = 365


def _privacy_doc_note(m: ModelMetadata) -> Optional[str]:
    """Strict privacy passes on the registry's documented data-handling status; say how fresh that documentation is so the user can re-check it."""
    from datetime import datetime, timezone
    raw = getattr(m, "last_verified_at", None)
    if not raw:
        return f"Strict privacy: {m.model_name}'s data-handling status is documented in the registry but carries no verification date; confirm it with the provider before relying on it."
    try:
        d = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return f"Strict privacy: {m.model_name}'s verification date could not be read; confirm its data handling with the provider."
    age = (datetime.now(timezone.utc) - d).days
    if age > PRIVACY_DOC_MAX_AGE_DAYS:
        return f"Strict privacy: {m.model_name}'s data-handling documentation was last verified {age} days ago; re-check it before relying on it."
    return None


def _registry_exclusions(items: List[Dict[str, str]]) -> List[ExclusionRecord]:
    return [ExclusionRecord(model_id=i["model_id"], code="registry_ineligible", requirement="routing eligibility from the live model registry", reason=i["reason"],
                            permanence="temporary", stage="registry_eligibility") for i in items]


def _annotate_access(rows: List[CandidateScore], models: Dict[str, ModelMetadata]) -> None:
    """Attach execution status to every ranked candidate. Runs after scoring, so credentials cannot influence rank."""
    for r in rows:
        m = models.get(r.model_id)
        if m is None:
            continue
        d = access_mod.describe(m)
        r.execution_ready = bool(d["execution_available"])
        r.execution_status = d["status"]
        if m.ecosystem_approved:
            r.model_category = m.ecosystem_category
            r.access_type = "open_at_destination"
            continue
        op = access_category.profile_of(m)
        r.model_category, r.access_type, r.pricing_category, r.free_tier_available = op.model_category, op.access_type, op.pricing_category, op.free_tier_available


def _executable_alternative(rows: List[CandidateScore], models: Dict[str, ModelMetadata], selection: Selection, access: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Best match vs best *executable* match. Computed only when the best match cannot run; never substituted silently."""
    if not selection.selected_model_id or not access or access.get("execution_available"):
        return None
    best = next((r for r in rows if r.model_id == selection.selected_model_id), None)
    for r in rows:
        if r.model_id == selection.selected_model_id:
            continue
        m = models.get(r.model_id)
        if m is not None and access_mod.describe(m)["execution_available"]:
            gap = round(best.robust_score - r.robust_score, 4) if best else None
            return {"model_id": r.model_id, "model_name": r.model_name, "provider": r.provider, "rank": r.rank, "score_gap_to_best_match": gap,
                    "statement": (f"The best catalogue match, {best.model_name if best else selection.selected_model_id}, cannot be run from AI Compass right now "
                                  f"({access.get('status', 'no execution route').replace('_', ' ')}). The best-ranked model that can run is {r.model_name} (rank {r.rank}"
                                  + (f", {gap:.3f} below on the robust score" if gap is not None else "") + "). It is offered as an alternative; it was not substituted."),
                    "substituted": False}
    return {"model_id": None, "substituted": False,
            "statement": f"The best catalogue match cannot be run from AI Compass right now ({access.get('status', 'no execution route').replace('_', ' ')}) and no other eligible model has a working execution route."}


def run(req: PipelineRequest, *, saved_weights: Optional[Dict[str, float]], user_id: Optional[str],
        catalog_loader: Optional[Callable[[str, str], Any]] = None, learning_loader: Optional[Callable[[str, List[str]], Dict[str, float]]] = None,
        observed_loader: Optional[Callable[[List[str]], Dict[str, Any]]] = None, adapter_factory: Optional[Callable] = None,
        sleep: Optional[Callable[[float], None]] = None, usage_loader: Optional[Callable[[List[str]], Dict[str, Any]]] = None, saved_explicit: bool = True, familiarity: Optional[str] = None) -> PipelineResult:
    t_start = time.perf_counter()
    stages: List[StageRecord] = []
    tm = _Timer(stages)

    def validate():
        if req.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if req.submit_prompt not in ("original", "optimized"):
            raise ValueError("submit_prompt must be 'original' or 'optimized'")
        if req.optimization_mode not in optimizer.MODES:
            raise ValueError(f"optimization_mode must be one of {optimizer.MODES}")
        return True
    tm.run("input_validation", "Input validation", validate)

    profile = tm.run("query_understanding", "Query understanding", lambda: understanding.analyze(req.query, req.task_type_hint),
                     lambda p: f"{p.primary_intent} · {p.complexity.category} · {p.domain}")
    if profile.category is not None:
        stages.append(StageRecord(name="category_resolution", label="Category resolution", status="completed",
                                  detail=f"{profile.category.label} (confidence {profile.category.confidence:.2f}); signals: {', '.join(profile.category.signals) or 'none'}"))
    prefs = tm.run("preference_resolution", "Preference resolution", lambda: preferences.resolve(
        profile, saved_weights=saved_weights, weight_overrides=req.weight_overrides, max_cost=req.max_cost, max_latency=req.max_latency, min_quality=req.min_quality,
        require_capabilities=req.require_capabilities, privacy_requirement=req.privacy_requirement, model_ids=req.model_ids,
        preferred_providers=req.preferred_providers, excluded_providers=req.excluded_providers, excluded_model_ids=req.excluded_model_ids,
        max_input_price_per_million=req.max_input_price_per_million, max_output_price_per_million=req.max_output_price_per_million, saved_explicit=saved_explicit, familiarity=familiarity),
        lambda p: f"weights from {p.weight_source.replace('_', ' ')}; {len(p.hard_constraints)} hard constraint(s)")

    if req.optimization_mode == "disabled" and not req.optimized_prompt:
        tm.skip("prompt_optimization", "Prompt optimization", "Disabled; the original prompt is used")
    optimization = optimizer.optimize(req.query, profile, req.optimization_mode, req.optimization_options)
    if req.optimization_mode != "disabled" or req.optimized_prompt:
        stages.append(StageRecord(name="prompt_optimization", label="Prompt optimization", status="completed",
                                  detail=("user-edited prompt supplied" if req.optimized_prompt else f"{req.optimization_mode} mode; intent preserved: {optimization.intent_preserved}")))

    loader = catalog_loader
    registry_report: Optional[Dict[str, Any]] = None
    task_evidence: Dict[str, list] = {}                  # measured, capability-scoped quality records for registry candidates (flag-gated)
    evidence_store = None                                # None = the scorer's own default store
    if loader is None:
        from app.services.model_registry import get_catalog_with_exclusions
        loader = get_catalog_with_exclusions
        if registry_discovery.enabled() and not (req.model_ids and all(i.startswith("eco/") for i in req.model_ids)):
            profile.capability_requirement = requirements_mod.derive(req.query, profile)

            def discover():
                d = registry_discovery.discover(profile.capability_requirement)
                if d.usable:
                    # Eligibility is judged for recommendation; whether AI Compass can also RUN a candidate is a separate question.
                    ok, excl_probe = filtering.filter_candidates(d.candidates, profile, prefs, mode="recommend")
                    if req.model_ids and not set(req.model_ids) & {m.model_id for m in d.candidates}:
                        d.fallback_reason = "The selected models are not registry candidates for this request."
                    elif not ok:
                        d.fallback_reason = "Every verified registry candidate failed a hard constraint: " + ", ".join(sorted({e.code for e in excl_probe})) + "."
                return d
            found = tm.run("registry_discovery", "Registry capability matching", discover,
                           lambda d: f"{len(d.candidates)} verified candidate(s) for {', '.join(d.requirement.capabilities) or 'no registry capability'}"
                                     + (f"; fallback: {d.fallback_reason}" if d.fallback_reason else ""))
            registry_report = found.report(found.usable)
            if found.usable:
                loader = lambda _task, _modality: (found.candidates, [])
                for a in profile.ambiguities:                  # the audience question still applies; its description of the approved pool does not
                    if a.kind == "intent_category":
                        a.message = ("It is unclear whether you want an AI assistant to use directly or a model/API to integrate into a project. "
                                     "Registry candidates are limited to those with a recorded basis for answering an ordinary request.")
                if settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED:
                    task_evidence = task_evidence_mod.records(found.candidates, profile.capability_requirement.capabilities, profile.task_type, found.evaluations)
                    derived = registry_bridge.usage_cost_records(found.candidates, registry_bridge.load_usage([m.model_id for m in found.candidates], usage_loader))    # cost from measured tokens
                    if task_evidence or derived:
                        evidence_store = dict(scoring.default_store())
                        for extra in (task_evidence, derived):
                            for mid, found_records in extra.items():
                                evidence_store[mid] = [*evidence_store.get(mid, []), *found_records]
                if req.mode == "execute" and not any(filtering.is_executable(m) for m in found.candidates):
                    req = req.model_copy(update={"mode": "recommend"})
                    registry_report["execution_note"] = "No verified candidate has an execution adapter, so this is a recommendation only."
    catalog, reg_excl = tm.run("candidate_discovery", "Candidate discovery", lambda: loader(profile.task_type, profile.required_modalities[0]),
                               lambda r: f"{len(r[0])} registry entries considered")
    exclusions: List[ExclusionRecord] = _registry_exclusions(reg_excl)
    if req.model_ids:
        known = {m.model_id for m in catalog} | {e["model_id"] for e in reg_excl}
        unknown = sorted(set(req.model_ids) - known)
        if unknown:
            raise ValueError(f"Unknown model pool selection: {', '.join(unknown)}")
        blocked = [e for e in reg_excl if e["model_id"] in set(req.model_ids)]
        if blocked:
            raise ValueError("; ".join(f"{e['model_id']} is excluded from routing: {e.get('reason', 'excluded by the live registry')}" for e in blocked))
    ecosystem_pool = bool(catalog) and all(m.ecosystem_approved for m in catalog)
    if ecosystem_pool:
        # Approved ecosystem: ONE pool, ONE ranking, recommendation only. Nothing is executed, so no response exists to evaluate or escalate from.
        req = req.model_copy(update={"mode": "recommend"})
        api_pool, app_pool = list(catalog), []
    else:
        api_pool = [m for m in catalog if m.entry_type == "inference_model"]
        app_pool = [m for m in catalog if m.entry_type != "inference_model"]
    models_by_id = {m.model_id: m for m in catalog}
    obs = tm.run("observed_evidence", "Observed performance evidence", lambda: (observed_loader or observed_mod.load_observed)([m.model_id for m in catalog]),
                 lambda o: f"{len(o)} model(s) with observed history")

    pool_name = "approved_ecosystem" if ecosystem_pool else "api_models"
    obs_latency = {k: v.latency_p50_seconds for k, v in obs.items() if v.latency_p50_seconds}

    def _filter(pool, mode, observed_latency=None):
        return filtering.filter_candidates(pool, profile, prefs, mode=mode, observed_latency=observed_latency)

    def do_filter():
        nonlocal pool_name
        passing, excl = _filter(api_pool, req.mode, obs_latency)
        if not ecosystem_pool and not passing and req.mode == "recommend" and app_pool:
            p2, e2 = _filter(app_pool, "recommend")
            if p2:
                pool_name = "applications"
                return p2, excl + e2
            return passing, excl + e2
        return passing, excl
    passing, excl = tm.run("hard_constraint_filtering", "Hard-constraint filtering", do_filter, lambda r: f"{len(r[0])} eligible, {len(r[1])} excluded")
    exclusions += excl
    floor = next((c.value for c in prefs.hard_constraints if c.kind == "min_quality"), None)
    if floor is not None and passing:
        # Minimum quality is a HARD constraint, applied before ranking. It reads the same task-specific quality cell the scorer uses (same store, same scope rules);
        # a candidate whose quality for this task is unknown cannot be shown to meet it, so it is excluded as unverifiable, never assumed to pass.
        store = evidence_store if evidence_store is not None else scoring.default_store()
        kept: List[ModelMetadata] = []
        for m in passing:
            cell = objective_cells(m, profile, ecosystem=bool(getattr(m, "ecosystem_approved", False)), store=store)["quality"]
            value = cell.value if cell is not None else None
            if value is None:
                exclusions.append(ExclusionRecord(model_id=m.model_id, model_name=m.model_name, provider=m.provider, code="quality_unverifiable", requirement=f"task quality ≥ {floor:g}",
                                                  reason="No rankable quality evidence exists for this kind of task, so the minimum-quality constraint cannot be verified", permanence="unknown", stage="hard_constraint_filtering"))
            elif value < floor:
                exclusions.append(ExclusionRecord(model_id=m.model_id, model_name=m.model_name, provider=m.provider, code="quality_below_minimum", requirement=f"task quality ≥ {floor:g}",
                                                  reason=f"Task-specific quality evidence is {value:.3f}, below the requested minimum {floor:g}", permanence="temporary", stage="hard_constraint_filtering"))
            else:
                kept.append(m)
        passing = kept

    cfg = ScoringConfig()
    rows: List[CandidateScore] = []
    learn: Dict[str, float] = {}
    norm: Optional[NormalizationDetails] = None
    selection = Selection(status="no_eligible_candidates", caveats=["No candidate satisfied the hard constraints."])
    guidance: Dict[str, Any] = {}
    if passing:
        if user_id:
            try:
                ll = learning_loader
                if ll is None:
                    from app.services.feedback_store import get_learning_bonuses as ll
                learn = tm.run("feedback_adjustments", "Personal feedback adjustments", lambda: ll(user_id, [m.model_id for m in passing]),
                               lambda d: f"{len(d)} model(s) adjusted by your past ratings")
            except Exception:
                learn = {}
        rows, norm = tm.run("multi_objective_scoring", "Multi-objective scoring", lambda: scoring.score_candidates(passing, profile, prefs, observed=obs, learning=learn, config=cfg, evidence_store=evidence_store),
                            lambda r: f"{len(r[0])} candidates scored")
        selection = tm.run("model_selection", "Model selection", lambda: scoring.select(rows, prefs, profile, cfg),
                           lambda s: f"{s.confidence_level} confidence")
        import re as _re
        if "image-generation" in (profile.required_capabilities or []) and _re.search(r"\banimat\w*|\bgif\b|\bmotion\b", req.query, _re.I):
            selection.caveats.append("The request mentions animation. Image models produce still images, not motion; "
                                     "for moving output, ask for a video clip instead.")
        if any(c.kind == "privacy_strict" for c in prefs.hard_constraints) and selection.selected_model_id:
            sel_m = next((m for m in passing if m.model_id == selection.selected_model_id), None)
            note = _privacy_doc_note(sel_m) if sel_m is not None else None
            if note:
                selection.caveats.append(note)
    else:
        tm.skip("multi_objective_scoring", "Multi-objective scoring", "No eligible candidates")
        tm.skip("model_selection", "Model selection", "No eligible candidates")
        guidance = filtering.no_candidate_guidance(exclusions)

    if registry_report and registry_report["used"] and rows:
        registry_report["ranking_basis"] = registry_discovery.ranking_basis(rows, sum(r.model_id in task_evidence for r in rows), bool(settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED))
    if registry_report and registry_report["used"] and selection.tie_break_applied and selection.tie_break_applied.startswith("approved-list order"):
        # Same ER-PCR final tie-break (list position); on the registry pool the list is ordered alphabetically, which says nothing about the models.
        selection = selection.model_copy(update={"tie_break_applied": "alphabetical model-name order (scores are exactly equal)"})
        selection.caveats.append("Tied candidates are listed alphabetically by model name. The first one is not shown to be better than the others.")

    level = prefs.familiarity
    reordered = bool(level) and [r.model_id for r in rows] != [r.model_id for r in sorted(rows, key=lambda r: scoring.tie_key_without_familiarity(r))]
    familiarity_report = {"level": level, "chosen": level is not None, "changed_listing_order": reordered, "effect": familiarity_mod.effect_statement(level, reordered)}
    if reordered and selection.decision_status != "no_eligible_candidates":
        selection.caveats.append(familiarity_report["effect"])

    # final prompt text
    selected_model = models_by_id.get(selection.selected_model_id) if selection.selected_model_id else None
    if not req.optimized_prompt and req.optimization_mode != "disabled" and selected_model is not None:
        optimization = optimizer.optimize(req.query, profile, req.optimization_mode, req.optimization_options, model=selected_model)
    if req.submit_prompt == "original" or req.optimization_mode == "disabled" and not req.optimized_prompt:
        prompt, source = req.query, "original"
    else:
        prompt, source = (req.optimized_prompt or optimization.optimized_prompt), "optimized"

    execution = ExecutionOutcome(status="not_requested", mode=req.mode)
    evaluation = EvaluationOutcome(status="not_requested", notes=["Recommendation mode: no model was run, so no response exists to evaluate."])
    if req.mode == "execute":
        if profile.risk.execution_blocked:
            execution = ExecutionOutcome(status="blocked", mode="execute", blocked_reason=profile.risk.execution_block_reason)
            evaluation = EvaluationOutcome(status="skipped", notes=["Execution was blocked."])
            tm.skip("execution", "Execution", profile.risk.execution_block_reason or "blocked")
        elif profile.needs_clarification:
            execution = ExecutionOutcome(status="blocked", mode="execute", blocked_reason="The query needs clarification before a model is run.")
            evaluation = EvaluationOutcome(status="skipped", notes=["Execution was blocked."])
            tm.skip("execution", "Execution", "Clarification required")
        elif not rows:
            execution = ExecutionOutcome(status="blocked", mode="execute", blocked_reason="No eligible executable candidate.")
            evaluation = EvaluationOutcome(status="skipped", notes=["Nothing was executed."])
            tm.skip("execution", "Execution", "No eligible candidate")
        else:
            policy = ExecutionPolicy(budget_usd=req.budget_usd)
            kwargs = {}
            if adapter_factory:
                kwargs["adapter_factory"] = adapter_factory
            else:
                # Production path: a recommended model without server credentials stays recommended but is skipped for execution.
                kwargs["access_blocked"] = {mid: access_mod.describe(m)["next_step"] for mid, m in models_by_id.items() if not access_mod.describe(m)["execution_available"]}
            if sleep:
                kwargs["sleep"] = sleep
            t0 = time.perf_counter()
            execution, evaluation = execution_mod.execute(ranked=rows, models=models_by_id, prompt=prompt, query=req.query, profile=profile, policy=policy,
                                                          prompt_source=source, evaluate=req.evaluate_response, **kwargs)
            stages.append(StageRecord(name="execution", label="Execution", status="completed" if execution.status == "succeeded" else "failed",
                                      duration_ms=round((time.perf_counter() - t0) * 1000, 2), detail=f"{len(execution.attempts)} attempt(s); {execution.status}"))
            stages.append(StageRecord(name="response_evaluation", label="Response evaluation", status="completed" if evaluation.status == "completed" else "skipped", detail=evaluation.status))
    else:
        tm.skip("execution", "Execution", "Recommendation mode")

    explanation = tm.run("explanation", "Explanation", lambda: explain.build(profile, prefs, rows, exclusions, selection,
                                                                              registry=registry_report if registry_report and registry_report["used"] else None))
    access = access_mod.describe(selected_model) if selected_model is not None else {}
    cfs: List[Dict[str, Any]] = []
    if rows and pool_name in ("api_models", "approved_ecosystem"):
        try:
            cfs = tm.run("counterfactuals", "Counterfactual analysis", lambda: counterfactual.compute(
                api_pool, passing, profile, prefs, base_id=selection.selected_model_id, mode=req.mode, observed=obs, learning=learn, cfg=cfg, observed_latency=obs_latency, evidence_store=evidence_store),
                lambda r: f"{len(r)} scenario(s) recomputed")
        except Exception:
            cfs = []
    catalogue = {"catalogue_total": len(catalog) + len(reg_excl), "considered": len(catalog), "excluded_by_registry": len(reg_excl), "eligible": len(passing) if pool_name == "api_models" or passing else 0,
                 "excluded_by_constraints": len(excl), "scored": len(rows), "selected": 1 if selection.selected_model_id else 0,
                 "credentials_used_for_comparison": False, "pool_source": "approved_ecosystem" if ecosystem_pool else ("model_registry" if registry_report and registry_report["used"] else "live_catalogue"),
                 "registry": registry_report,
                 "category_resolved": profile.category.category if profile.category else None, "category_members": len([m for m in catalog if profile.category and (m.ecosystem_category == profile.category.category or profile.category.category in m.secondary_categories)]) if ecosystem_pool else None,
                 "audience": profile.audience.kind, "category": profile.audience.category, "intent_ambiguous": profile.audience.ambiguous}
    _annotate_access(rows, models_by_id)
    exec_alt = _executable_alternative(rows, models_by_id, selection, access) if rows and not ecosystem_pool else None
    prov = provenance_mod.build(query=req.query, mode=req.mode, task_hint=req.task_type_hint, prefs=prefs, models=catalog, observed_latency=obs_latency, learning=learn, pool=pool_name,
                               evidence=evidence_store if evidence_store is not None else scoring.default_store())
    conf_report = confidence_mod.build(profile, selection, access, execution, evaluation)
    status = "needs_clarification" if profile.needs_clarification and rows else ("no_eligible_candidates" if not rows else "ok")
    return PipelineResult(
        mode=req.mode, status=status, profile=profile, optimization=optimization, preferences=prefs, candidates=rows, exclusions=exclusions, normalization=norm,
        selection=selection, explanation=explanation, execution=execution, evaluation=evaluation, stages=stages, candidate_pool=pool_name,
        no_candidate_guidance=guidance, access=access, counterfactuals=cfs, catalogue_summary=catalogue, provenance=prov, confidence_report=conf_report, executable_alternative=exec_alt, prompt_used=prompt, prompt_used_source=source, scoring_config=cfg,
        routing_latency_ms=round((time.perf_counter() - t_start) * 1000, 2), model_lookup=models_by_id, familiarity=familiarity_report)
