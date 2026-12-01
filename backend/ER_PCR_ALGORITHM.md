# ER-PCR — Evidence-aware Robust Preference-Constrained Routing

One recommendation algorithm for AI Compass. It replaces the scoring and selection stages of the unified algorithm; the six-stage pipeline, the API shape, the approved-ecosystem category-first design and the registry are unchanged. Deterministic, no LLM, no provider or network call, no database migration.

Status of claims: everything below is **implemented** unless it says *future*. No claim here is a measured accuracy improvement: AI Compass has no independently labelled ground truth, so none can be made.

## 1. Defects found in the previous algorithm (root causes)

| # | Defect | Root cause | Correction |
|---|---|---|---|
| D1 | Hand-set editorial quality, latency, reliability and risk numbers decided winners | Registry numbers were scored as if measured | Tiered evidence; only documented/measured/derived-with-named-process evidence may rank (§3) |
| D2 | A candidate with more filled-in metadata could beat a better candidate | Confidence/evidence coverage was added into the score; missing values were scored as a 0.5 prior minus a penalty | An unknown earns **no credit** and is reported as a gap; coverage never adds to suitability (§4) |
| D3 | Every objective ranked, including ones the user never asked about | Default weights applied to all five dimensions | Task fit, quality, reliability and risk always rank (amendment A1); cost, latency and any re-weighted objective rank only if the **user** prioritised them; the rest are displayed (§4) |
| D4 | Query-inferred multipliers (difficulty, sensitivity) changed rankings | Hand-set constants (x1.25, x0.9 …) shared the weight vector with stated wishes | Inferred multipliers are display-only; explicit wording ("cheaply", "very accurate") is a stated priority |
| D5 | "cheaply" was not recognised as a cost request | Regex matched `cheap`/`cheapest` only | Lexicon extended (`cheaply`, `cheaper`, `affordable`, `economical`, `low-priced`) |
| D6 | Pool-dependent normalisation | min-max over the current candidates | Fixed log anchors, independent of other candidates (§4) |
| D7 | Ties silently resolved by list order | tolerance window / list order | Exact ordering; any tie is reported as `indistinguishable` with the tied set |
| D8 | Confidence read as accuracy | single heuristic number | Renamed in text: a decision-reliability index, "not a probability"; capped when evidence is insufficient |
| D9 | Offline-evaluation baselines read ranked utilities | utilities used for display and ranking alike | Baselines read the displayed (labelled editorial) value explicitly |

## 2. Pipeline (unchanged stages, new internals)

1. Query understanding (`understanding.py`) — deterministic lexical rules; explicit requests vs inferred difficulty/sensitivity kept apart (`WeightAdjustment.origin`). Not machine learning.
2. Eligibility (`filtering.py`) — hard constraints; unknown price cannot satisfy a cost cap; unknown privacy cannot satisfy a mandatory privacy requirement; every exclusion is a structured record.
3. Evidence cells (`cells.py`, `evidence.py`, `data/evidence_records.py`) — one cell per (candidate, objective).
4. Scoring (`scoring.py`, `decision.py`, `normalization.py`, `policy.py`).
5. Selection + decision status (`scoring.select`, `decision.status`, `robustness.py`).
6. Explanation (`explain.py`).

All thresholds are in `policy.py` (`ErPcrPolicy`).

## 3. Evidence

| Tier | Meaning | May rank |
|---|---|---|
| T3 measured | dated measurement or observed telemetry with a sample | yes |
| T2 documented | published by the provider/vendor, or registry value with named provenance | yes |
| T1 estimate | derived by a named deterministic process (e.g. request cost from unit prices, completion time from measured speed) | yes |
| T1u unverified estimate | hand-set registry number with no named source or method | **no** — displayed and labelled |
| T0 unknown | no value | no |

**Evidence-pipeline rules (engine 2.1.0, scoring 3.1.0).** These change what reaches a cell, not any equation in section 4.

- **No hand-set model numbers.** The per-product and per-application rating tables and the seed-catalogue estimates were deleted. Numbers carried by an already-persisted catalogue are dropped on read unless their provenance is measured or benchmarked (`catalog/registry.to_metadata`). The T1u tier remains for any unverified value that arrives from a source.
- **Dates belong to evidence.** `ModelMetadata.metric_dates` holds when a price (etc.) was verified. A catalogue refresh time is never used as an evidence date. Undated evidence is flagged `undated` and keeps its tier (an undated T3 counts as T2).
- **Windows by kind.** `EvidenceRecord.kind` selects the window; provider performance figures use the 30-day telemetry window.
- **Status per cell:** measured, documented, estimated, unverified, unknown, stale, conflicting, invalid. Records are chosen by tier, then date, then sample size; equally strong and recent records whose utilities differ by more than `evidence_conflict_tolerance` (0.02) are conflicting and do not rank. An invalid value never displaces a valid one.
- **Cost.** A per-request cost computed from unit prices is a **T1** estimate (`request_cost_v1`). An aggregator price list is registry data with named provenance and may rank; an aggregator's zero price is not treated as free. Without an endpoint price, model-level reference prices may be applied (`reference_request_cost_v1`, evidence bridge only); another route's price is shown as a reference only. The approved pool's access-class utility (policy `access_class_utility`) is an ordinal policy, never compared with USD costs.
- **Latency.** `completion_time_v1` = time to first answer token + estimated output tokens / output tokens per second, T1, only when both come from one source (evidence bridge only). It reflects the source's environment, not the user's.
- **Risk.** Suitability = 1 − exposure, only where data handling is evidenced (documented restricted handling, or a record whose value **is the exposure**). Otherwise unknown. The query's sensitivity is a property of the request and is no longer turned into a model score.
- **AA prices by identity (matcher m3).** An exact model match attaches that row's price. A model Artificial Analysis lists once per reasoning setting gets its **price only** when the base name equals exactly one catalogue record of the same developer, every qualifier is a reasoning setting, and every row carries the same non-zero input and output price (`normalize.family_prices`). Benchmarks and speed are never joined across settings. Two records with one name are ambiguous and get nothing.
- **Verification date.** An unchanged value keeps its history row and is re-pointed at the latest retrieval, which dates it for freshness. A model-level price a complete snapshot no longer supports is closed, never deleted.
- **How cost moves a suggestion.** As in the paper's P_r: cost ranks only when the user prioritises it (a weight above the default share, or wording such as "cheaply"). A price change then moves that model's cost utility on the fixed log anchors and can change the order. With cost the only prioritised objective its weight is 0.45 however far above the default it is set; the relative sizes of weights matter only among two or more prioritised objectives. The anchors are logarithmic, so a change must be large enough to close the gap. The decision fingerprint includes the evidence records, so a price change changes it.
- **References.** Real figures that may not rank (benchmarks without a verified scale and task scope, speed inputs, other routes' prices) travel in `CandidateScore.references` with source, date and reason.

Rules: stale evidence is demoted one tier; an undated T3 counts as T2; evidence applies only to the exact `model_id` (ids carry the version) and a matching task scope; freshness windows are per-metric policy (pricing 90 d, benchmark 180 d, telemetry 30 d, capability/privacy 365 d). Each metric carries value, unit, source, tier, date, scope, method, sample size, freshness and a note. `data/evidence_records.py` is the application-level store (empty on purpose — no value is fabricated); adding an `EvidenceRecord` needs no migration. The `plan` field is recorded but not yet matched (*future*).

## 4. Mathematics

Objectives J = {fit, quality, cost, latency, reliability, risk}; every utility u ∈ [0,1], higher always better.

- **Fixed-anchor normalisation.** cost: u = 1 − (log₁₀c − log₁₀c_best)/(log₁₀c_worst − log₁₀c_best), clamped, c in USD/request, anchors 1e-5…0.1; latency likewise with 0.2…60 s; c=0 → 1. NaN, infinite or negative → unknown (never best or worst). Risk suitability = 1 − exposure; exposure comes only from evidence (section 3).
- **Primary set P** = {fit} ∪ {d : the user's normalised explicit weight of d exceeds its default share}. Inferred multipliers never enter. "Explicit" means weights the user deliberately set: a per-request `weight_overrides`, a saved profile **only when `preferences_customized` is true**, and explicit wording in the query. An untouched saved profile or group default is displayed and resolved as before but contributes the system defaults to P, so it cannot make an unstated priority look stated (`ResolvedPreferences.base_is_explicit`; `pipeline.run(..., saved_explicit=...)`, default `True` for callers that do not say).
- **Weights.** P = {fit}: w_fit = 1. Otherwise w_fit = f (0.55), w_d = (1−f)·e_d / Σ_{k∈P\{fit}} e_k, e_d the explicit weight of d. Weights are validated (finite, ≥ 0, sum > 0) and rejected, never silently repaired.
- **Score.** S_i = Σ_{d∈P} w_d · u_id · 1[cell (i,d) is rankable]. Best case U_i = Σ w_d · (u_id if rankable else 1) (displayed, and used by the rival rule in section 5). Gaps_i = {d ∈ P : not rankable}. An unknown is neither zero nor perfect: it earns nothing and is reported.
- **Order (exact).** (−round(S,12), −feedback, not preferred_provider, known cost, familiarity rank, approved-list order, model_id). Scores are stored and compared at 12 decimal places everywhere (ordering, exact-tie detection, weight margin); decision rules compare the unrounded values. Personalisation feedback (bounded ±0.12 = `policy.feedback_cap` = `feedback_store.MAX_LEARNING_BONUS`) can only separate candidates whose evidence-credited scores are exactly equal. The order of two candidates depends only on those two, so adding or removing others cannot change it.
- **Familiarity rank (added with the user familiarity preference).** 0 for every candidate unless the user explicitly chose `beginner` (ready-to-use applications first) or `proficient` (documented API access first). It is read from documented access facts, not a usability rating; it only replaces list order among candidates still equal after score, feedback, preferred provider and cost. Scores, eligibility, weights, rival bound, weight margin and decision status are unaffected (`tests/test_familiarity.py`). See `app/services/routing_engine/familiarity.py`.
- **Weight margin (exact).** Smallest total-variation weight shift at which a rival ties or overtakes the leader. With a_d, b_d the credited utilities of leader and rival (unknown = 0), δ_d = a_d − b_d, G(w) = Σ w_d δ_d and TV(w, w′) = ½ Σ|w′_d − w_d| over w′ in the simplex: margin = min { TV(w, w′) : G(w′) ≤ 0 }, which is 0 when G(w) ≤ 0 and **None only when δ_d > 0 for every objective** (the leader is strictly ahead everywhere). A rival that never leads but ties the leader on some objectives therefore has a finite margin (all weight moved onto the tied objectives); a rival that strictly leads somewhere has the usual fractional-knapsack value. The reported margin is the smallest over all rivals. Solved exactly by the fractional-knapsack solution (`robustness.py`, verified against brute force and an independent LP). Stability = min(1, margin/0.10).

Why not minimax/maximin/Hurwicz: with unverifiable unknowns they would let an invented best/worst case decide. The design separates *suitability* (S), *evidence reliability* (gaps, tiers) and *decision robustness* (weight margin, ties) instead.

## 5. Decision status

`no_eligible_candidates` · `needs_clarification` · `insufficient_evidence` (a prioritised objective cannot be verified for the top candidate, **or** a rival's best case exceeds the leader's credited score, see below) · `indistinguishable` (exactly equal evidence; returned as a set via `alternative_ids`) · `qualified` (feedback separated them, or the lead is not robust to a 10 % re-weighting) · `recommended`. `selection.status` keeps its old value ("selected") for client compatibility; `decision_status` is additive.

**Rival optimistic-bound rule.** Let i* be the top candidate. If any other eligible candidate j has `U_j > S_i* + ε` with `ε = policy.rival_upper_epsilon = 1e-12`, the status is `insufficient_evidence`: j's unverified objectives could still lift it above the leader, so the leader is not verified as best. ε is a numerical tolerance only and is deliberately separate from `near_tie_margin` (0.005, display-only). The rule uses the unrounded S and U. Precedence is unchanged: `no_eligible_candidates` > `needs_clarification` > `insufficient_evidence` (leader gap or rival bound) > `indistinguishable` > `qualified` > `recommended`. The reason text names the rival and its evidence gap; rivals are added to `alternative_ids`; ranking order is not changed by the rule.

**Weight stability.** `weight_stability = min(1, weight_margin / 0.10)` is reported on every pool wherever a margin was computed (an exact tie gives margin 0 and stability 0). When no weight can move (task fit is the only objective) no margin exists and `weight_stability` stays `null`; nothing is approximated.

**Against the research paper** (*AI_Compass_Research_Paper_Final-2*, §3.5). P_r, the 0.55 task-fit share, S_i, U_i, Stability = min(1, δ/0.10), the tiers, the freshness windows and the status names match. Differences, for the authors to settle:

1. **Rival bound.** The paper calls U_i a display and gap-finding value. This implementation also uses it to *qualify* (never to order): a leader that a rival's best case exceeds is `insufficient_evidence`. Switch: `ErPcrPolicy.rival_upper_bound_rule`.
2. **Familiarity rank** in the exact-tie order is not in the paper.
3. **Not given by the paper** (implemented as policy here): utility formulas and anchors for each metric, the access-class ordering, conflict handling, and the completion-time estimate.
4. **Margin wording.** The paper says the change needed to "reverse" a ranking and §2.4 says "tie or even become the leader"; the code uses tie-or-overtake.
5. **Missing equation.** §3.5.4 describes the margin in words only.

## 6. API / frontend

Per-objective evidence (`engine.candidates[].evidence[d]`) carries `status`, `utility` (null unless rankable), raw value, unit, tier, source, url, date, method, scope, freshness, sample size and `used_in_ranking`; the interface displays these and calculates nothing. `scoring_config.policy` records the policy used. Legacy `model_scores[].*_score` fields are nullable and never zero-filled; response-evaluation scores are null when nothing was evaluated.

Additive fields: `ResolvedPreferences.base_is_explicit` (appears in the `engine.preferences` payload; the OpenAPI schema is unchanged), `Selection.decision_status/decision_reason/alternative_ids/evidence_gaps/not_ranked`; `CandidateScore.score_upper/evidence_gaps`; `MetricEvidence.tier/used_in_ranking/freshness/source/date/sample_size`. `utilities[d]` may now be `null` (unverified). The Route Query page shows the decision status and the equally-suitable set.

## 7. Runtime

No network or provider call in ranking (asserted by a test that blocks `socket.connect`). Measured on this development machine with `python research/er_pcr_benchmark.py` (median / p95): 50 candidates — filter+score+select 4.9 / 7.4 ms; full pipeline 20.2 / 28.3 ms. 200 candidates — 22.3 / 36.5 ms and 96.3 / 148.7 ms. Machine-specific; not a latency guarantee. Request-level caching of the registry already exists in the pipeline.

## 8. Limitations (honest)

- **No ground truth.** Nothing here shows that recommendations are more *accurate*. The design makes them more *defensible*: every ranking input is documented, measured or derived by a stated rule.
- **Cost of the brief's rule.** Excluding unverified editorial ratings means that without evidence records, many requests cannot be separated. On the 27-query approved-ecosystem evaluation set, before the rival rule 20 queries returned `indistinguishable`, 3 `needs_clarification`, 3 `recommended`, 1 `insufficient_evidence`; after it 19 / 3 / 3 / 2. Previously every query returned a single ordered answer driven partly by editorial ratings. Filling `evidence_records.py` with sourced benchmarks is the path to more separation.
- **Effect of the rival rule (27-query approved-ecosystem set, measured before/after).** With no stated priority, 1 query changes (`ap1`: `indistinguishable` → `insufficient_evidence`); with a stated cost priority, 11 queries change (8 of 11 `recommended` and 1 of 1 `qualified` become `insufficient_evidence`; 12 of 24 answerable queries end `insufficient_evidence`), because products without a documented access class have an unverified cost and a best case of 1. This is the intended consequence of the rule on sparse evidence. Adding sourced records to `evidence_records.py` is what removes it.
- **Deferred (known, not forgotten).** (1) *Resolved:* cost (USD/request) and latency (seconds) evidence records now use the fixed log anchors (`cells._record_utility`); invalid values stay unknown. Records for every other metric are still read as 0-1 values. (2) Observed-telemetry cells are marked `fresh` because they are read over a 30-day window. The `max_latency` hard constraint still reads declared or observed latency, not evidence records. (3) `scoring.is_scored` and the explanation count only measured/documented evidence, not T1. (4) `EvidenceRecord.plan` is recorded but not matched. (5) Duplicate `MARGIN_FULL`/`is_ecosystem` definitions and the unused `strict_leader` parameter of `decision.status`.
- **Data coverage is the binding limit.** No approved product has a measured quality, latency, reliability or data-handling value. Counts on the dev registry change with each sync; see the sync report. Before the 2026-12-01 AA sync (616 published models, bridge on) models with rankable evidence were: quality 0, cost 37, latency 10, reliability 0, risk 0. The AA benchmark definitions record no verified scale or task scope, so they cannot rank quality until the authors decide both.
- Quality-focused requests become `insufficient_evidence` until a benchmark record exists for the model and task.
- The live-pool default ranks on task fit only; price, speed, reliability and quality are shown, and rank only when the user prioritises them (or telemetry exists).
- Task fit comes from declared capabilities/tasks and documented vendor features; it is a lexical match, not a measured capability.
- Freshness windows and anchors are policy choices, not empirical constants.
- The decision-reliability index (0–1) is a heuristic summary, not a calibrated probability.
- Database tests need `TEST_DATABASE_URL` (a disposable database; `scripts/run_db_tests.py`). Without it they are skipped.


## Amendment A1 (2026-12-02): standing objectives

On the project owner's instruction, `ErPcrPolicy.default_primary = ("quality", "reliability", "risk")`. The primary set P is now task fit, these three, and any further objective the user prioritised. Weights over P keep the existing form (w_fit = 0.55; the remaining 0.45 is shared in proportion to the explicit weights, which are the system defaults 0.30, 0.20 and 0.10 unless the user changed them), so with no stated priority the weights are fit 0.55, quality 0.225, reliability 0.15 and risk 0.075. This makes the approved metrics count in every score: task success and instruction following (quality), operational success (reliability) and safety (risk); capability support and context window count through task fit and eligibility.

Unchanged: every equation, the normalisation anchors, the evidence tiers and freshness windows, the unknown-evidence treatment (an unknown is not credited, and the best-case bound U shows what it could add), the rival-bound rule, robustness and the decision statuses. Consequences to expect: a candidate with less evidence scores lower, and a rival with gaps in a standing objective can keep the top candidate at `insufficient_evidence` (the existing rival-bound rule). Setting `default_primary = ()` restores the earlier behaviour (fit alone unless the user prioritises). The earlier text of sections 3 and 4 that describes the fit-only default describes that restored mode. The decision-mathematics tests run in that mode (`tests/conftest.py`, LEGACY_FIT_FIRST); the new default has its own tests in `tests/test_default_objectives.py`.
