# Routing pipeline: what actually runs (2026-12-02)

Request → `POST /route-and-generate` (`api/routes/routing.py`) → `routing_engine/pipeline.run`:

| # | Stage | Code | Output |
|---|---|---|---|
| 1 | Understanding | `understanding.analyze` | `QueryProfileV2`: primary and secondary intents, task type, domain, complexity, required capabilities and modality, keywords, entities, constraints, ambiguities, heuristic classification confidence |
| 2 | Category | `ensemble.decide` then `ecosystem.resolve` | ONE approved category (conversational, image, video, music_voice, document_design, api_models, coding). Explicit user task type wins. Otherwise three voters: the phrase rules, a learned Naive Bayes classifier (`learned.py`, trained from `app/data/routing_examples.jsonl`) and an OPTIONAL semantic nearest-neighbour layer (`semantic.py`, static embeddings, needs `requirements-semantic.txt` and `scripts/fetch_semantic_model.py`). Weights and calibration are fitted on `tests/data/validation_prompts.jsonl` (`scripts/fit_routing_ensemble.py`). The rules' guards veto (text about a medium, negated code, an app that handles media). An explicit imperative the rules matched strongly is not overruled. Below the fitted threshold the request is flagged for clarification |
| 3 | Preferences | `preferences.resolve` | objective weights and the HARD constraints: max cost, max latency, strict privacy, min quality, required capabilities, provider limits |
| 4 | Hard eligibility | `filtering.filter_candidates` and the minimum-quality check in `pipeline` | exclusions with a code and reason (`category_mismatch`, `subtype_unsupported`, `feature_unsupported`, `capability_not_documented`, `cost_unverifiable`, `latency_unverifiable`, `privacy_unverified`, `quality_unverifiable`, `quality_below_minimum`, `lifecycle_excluded`). Unknown never passes |
| 5 | Evidence | `cells.objective_cells`, `evidence.quality_scopes` | one cell per objective from the evidence store; quality uses the TASK's own benchmark scope, and instruction following only for requests that carry format/length instructions |
| 6 | Scoring | `decision.score`, `scoring.score_candidates` | ER-PCR credited score S and best-case bound U; unknown objectives earn nothing |
| 7 | Selection | `scoring.select` | exact order; ties broken by the approved-list order and reported; status `recommended`, `qualified`, `insufficient_evidence`, `indistinguishable`, `needs_clarification`, `no_eligible_candidates` |
| 8 | Explanation | `explain.build` | built from the profile, exclusions, ranking and evidence cells only |

## Formula and weights (frozen; `routing_engine/policy.py`)

`S = Σ_d w_d · u_d` over objectives with rankable evidence (T1 or stronger, within its freshness window); unknown objectives are not credited and widen the best-case bound `U`.
Weights: fit `w = 0.55`; the other `0.45` is shared in proportion to the explicit weights of the always-ranked objectives `quality, reliability, risk` plus any the user prioritises (cost, latency).
Default result with no stated priority: fit 0.55, quality 0.225, reliability 0.15, risk 0.075 (amendment A1, 2026-12-02). Fit = 0.5·feature fit + 0.3·intent fit + 0.2·category fit
(intent fit only for categories where intent separates products). Freshness: pricing 90 d, benchmark 180 d, telemetry 30 d, capability and privacy 365 d.
Unchanged by this work: the formula, the weights, the qualification rules and the rival-bound rule.

## Changes made on 2026-12-02 that sit INSIDE the frozen method (code repairs, not methodology changes)

* Which evidence applies to which task (`quality_scopes`): instruction-following scores no longer score open writing, Q&A or research.
* Product estimates use the median of results inside the 180-day benchmark window (was: lowest of every model ever tested, dated by the oldest result).
* Evidence audit: figures aggregated from other developers' models, and pool or category proxies, are rejected (`research/audit/`).
* New hard constraint `min_quality` (API field `min_quality`, 0-1), evaluated before ranking on the same task-specific quality cell the scorer uses.
* New eligibility: documented medium capabilities (`image-generation`, `video-generation`, `audio-generation`, `music-generation`, `presentation`, `embedding`) and the artefact-defining feature of the request.

## Items that need an explicit research decision (not changed)

1. **Tie-break by approved-list order.** With UNKNOWN quality for most open tasks (writing, planning, general Q&A) several assistants have exactly equal or near-equal scores, and the list order decides the listed winner. The decision status says so. Real task-quality evidence is the fix, not another tie-break.
2. **Standing objectives (A1)** make reliability and safety count for every request, including where they are proxies.
3. **Frontend**: `min_quality` is accepted by the API but has no control in the Route Query constraints panel yet.

## Benchmark and tests

`python -m benchmarks.route_engine_benchmark` runs 72 labelled scenarios (`benchmarks/scenarios.py`, >= 10 per category) through this production path with the committed evidence; `tests/test_approved_routing_scenarios.py`, `test_approved_routing_regression.py` and `test_approved_routing_audit.py` check it. The earlier benchmark injected its own legacy catalogue and never exercised this path.

## Request understanding: measured accuracy (2026-12-02; `python scripts/evaluate_routing.py`)

| Set | Rules alone | Full pipeline with semantic layer | Without the optional semantic layer |
|---|---|---|---|
| Held-out, unseen (70 prompts, never used for training or fitting) | 70% | 93% | 89% |
| Validation (56 prompts, used to fit the ensemble) | 70% | 95% | 82% |

Caveats: the held-out set is small and was written by the same author as the training data, 46 near-duplicates of it were removed from training, and a few of its
labels are arguable. The training prompts include the app's own example gallery (in-sample by design). The semantic layer adds numpy and a 30 MB model; it is not installed
on the Vercel deployment unless added to the build, which is why the without-semantic row is reported. Stated confidence is calibrated on out-of-fold data, and on the held-out set it
averaged 0.89 when right and 0.67 when wrong.

## Prompt Optimizer 3.0

`routing_engine/prompt_craft.py` holds the knowledge (slot detection, one blueprint per task family, the rubric); `routing_engine/optimizer.py` builds and verifies.

1. **Read** what the prompt already states (audience, tone, length, format, style, camera, genre, error text, pasted material).
2. **Family** from the routing engine's category first, then intent (coding, debugging, writing, summarisation, image, video, music, presentation ...). A coding prompt that describes a failure is refined to debugging.
3. **Build** per family: task, the details you stated, how to respond, output format, what to do about missing information, a self-check. Advanced adds a role, a suggested structure and data isolation. One-line factual questions get a short form, not a template; already-structured prompts are only tidied; prompts under three words are not inflated.
4. **Missing details** only the user can supply are returned with a fill-in line and never invented.
5. **Measure**: one rubric scores the original and the result; `score_potential` is the ceiling if the user adds the missing details. A rewrite that scores lower than the original is discarded.
6. **Verify**: every word, number, quoted string and code block of the original must survive; the library text contains no digits, so no figure can be invented.

The score measures prompt completeness. It is not a prediction of answer quality. Tests: `tests/test_prompt_optimizer_v3.py` (invariants over the held-out and validation prompts, all modes).
