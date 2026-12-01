# Research benchmark integration: results

Date: 2026-12-01. Base commit `78576ac`, with uncommitted work. ER-PCR was not changed.

## Summary

- Four datasets were downloaded and verified. MODEL-SAT could not be obtained.
- 13 catalogue models gained benchmark results in the Model Pool. 56 dataset model entries that could not be matched appear as display-only records.
- 14 quality records qualify as ER-PCR evidence: coding for 8 models and math for 6.
- **Live recommendations do not change today**, even with the evidence switched on. All 8 models with evidence are marked retired in the development
  catalogue, so none is a routing candidate.
- Cost, latency, reliability, risk and task fit gained **no** ranking evidence. No dataset supports them.

## Downloads

| Dataset | Revision | Files | Size | Data licence |
|---|---|---|---|---|
| `withmartian/routerbench` | `784021482c3f` | 4 | 1.47 GB | not stated |
| `NPULH/LLMRouterBench` (with the authors' run configs) | `b95870f9e60c` | 5 | 1.28 GB | MIT |
| `ulab-ai/xRouteBench` | `ea4b6e1b29d9` | 42 | 47 MB | not stated |
| `ulab-ai/PersonaRoute-Bench` (subset) | `c3d47ac12011` | 9 | 160 MB | Apache-2.0 |

Large files are checked against the host's SHA-256; others by size, then by a recorded SHA-256. URLs and dates are in each `_download.json`.
PersonaRoute's six large files (about 90 GB) did not fit on disk. They replay the same 240 questions with simulated users. MODEL-SAT's linked
repository returns Not Found.

## Model matching

| Dataset | Exact | Alias (letter case) | Version mismatch | Ambiguous | Unmatched |
|---|---|---|---|---|---|
| LLMRouterBench | 8 | 0 | 0 | 25 | 7 |
| xRouteBench | 3 | 2 | 4 | 0 | 9 |
| RouterBench | 0 | 0 | 0 | 1 | 10 |
| PersonaRoute | 0 | 0 | 0 | 3 | 11 |

Only provider API IDs attach a model. Where the authors used a private endpoint or published no ID, the model stays ambiguous even if its name looks
right. This includes `deepseek-r1-0528`, `claude-opus-4.1` and `gpt-4.1` in LLMRouterBench.

## Which results became evidence

| Task type | Source | Models | Questions each | Run dates |
|---|---|---|---|---|
| coding | LLMRouterBench, LiveCodeBench | 8 | 520 | 2025-10 |
| math | LLMRouterBench, LiveMathBench | 6 | 72 | 2025-10 to 11 |

All other results are display-only. The pool data holds 1,477 (dataset model, benchmark) rows; each shows why it is or is not evidence.

**Freshness.** Every record is older than 180 days. The existing rule demotes it from documented to estimate, which can still rank. The interface says
"Stale" or "Not eligible".

### Two rules added after seeing the data

Both were added during the audit, so they were not declared in advance. Neither looks at which model wins.

1. **Faulty scorer: xRouteBench is display-only.** Its `gsm8k` prompt requires no answer format, yet answers whose final number is correct are scored
   wrong: 14 of gpt-oss-120b's 143 failures against 0 to 7 for other models. On its `math` set, gpt-oss returns 32% to 38% empty answers; on AIME, 95%.
   On `human_eval`, gpt-oss-120b scores under 1%. Generation settings are not documented. The check is rerun by `audit.py`.
2. **Empty answers: over 5% on a benchmark means no evidence.** This drops GLM-4.6 and Qwen3-235B-Thinking from math.

| Empty-answer limit | Coding models | Math models |
|---|---|---|
| 1% | 7 | 4 |
| 5% (used) | 8 | 6 |
| 10% | 8 | 7 |
| none | 8 | 8 |

Without rule 1, math evidence would come from xRouteBench `gsm8k` and would include one published model, gpt-oss-120b. It would score below a 24B
model, partly for the scorer reason above.

**Remaining limitation.** LLMRouterBench scores include following the required answer format within the run's token limit. LiveMathBench's prompt does
require `\boxed{}`. On LiveCodeBench, Gemini 2.5 Pro and Qwen3-235B-Thinking have empty extracted code on 13% to 15% of questions, with non-empty raw
output. These count as failures, as the benchmark counts them.

## Evaluation

ER-PCR's own scoring and selection ran on questions that informed no evidence (overlap checked: zero under both text keys). The numbers below are the
share of held-out questions the chosen model solved, with a 95% bootstrap interval.

| Method | Coding (535 questions) | Math (48 questions) |
|---|---|---|
| ER-PCR, quality priority | 0.813 (0.781 to 0.847) | 0.771 (0.646 to 0.875) |
| ER-PCR, no stated priority | 0.626 (0.585 to 0.669) | 0.771 |
| ER-PCR, cost priority | 0.617 | 0.771 |
| ER-PCR, quality and cost | 0.617 | 0.750 |
| Strongest on the evidence half | 0.865 (0.836 to 0.895) | 0.750 |
| Random choice (expected) | 0.687 | 0.698 |
| Cheapest list price | 0.617 | 0.771 |
| First by ID | 0.645 | 0.729 |
| Per-question oracle (not achievable) | 0.914 | 0.833 |

How to read this:

- **ER-PCR did not beat the simplest evidence baseline on coding.** The cause is query understanding, not ranking: only 4 of 535 LiveCodeBench problems
  are classed as `coding`. 353 are classed as `math`, so the math evidence is applied to them.
- With a quality priority, on questions classed in scope, ER-PCR picks the same model as "strongest on evidence". This is expected because quality is
  the only quality-bearing signal. Evidence is per task type, not per question.
- With no stated priority, quality does not enter the score. That is ER-PCR's design: only task fit and up-weighted objectives count. The tie-break
  then picks the cheaper known price.
- The math intervals overlap completely. No method can be called better.

**Candidate filter.** For these plain questions, the unchanged filter admits none of the models in 534 of 535 coding cases and all 48 math cases. They
are developer-API routes without documented general-purpose evidence. The table above therefore evaluates **ranking on a fixed candidate set**, not the
full pipeline.

**Does the evidence carry over to other benchmarks?** Rank agreement (Kendall tau-b) with the coding evidence:

| Compared with | tau-b |
|---|---|
| Held-out half of LiveCodeBench | 0.91 |
| Arena-Hard coding (model-judged) | 0.79 |
| SWE-bench (repository repair) | **0.07** |

Math agrees 0.64 with its own held-out half, 0.14 with AIME and −0.14 with Arena-Hard math. With 6 models and few questions, **the math evidence does
not generalise reliably**. "Coding" evidence from competitive programming says little about repository work.

### Behaviour of the router

| Property | Coding | Math |
|---|---|---|
| Hard constraints met (full filter, builder request) | 20/20 | 20/20 |
| Repeated runs give identical output | yes | yes |
| Quality priority picks | GPT-5 | GPT-5 |
| Cost priority picks | Qwen3-235B | Qwen3-235B |
| Same choice under resampled evidence, quality priority | 100% | 91% |
| Same choice under resampled evidence, quality and cost | 61% (decision margin 0.025) | 84% |
| Same choice with one record removed, quality priority | 7/8 | 5/6 |
| Same choice with half the records removed, quality priority | 50% | 55% |
| Median ranking time | 0.5 ms | 0.4 ms |

Without benchmark evidence, a quality priority returns "insufficient evidence". Treating the same records as fresh changes no choice. Latency,
reliability and risk have no rankable cell in any decision. Quality is rankable in about half the coding candidate cells, because misclassified
questions use another task's records.

Baselines E1 to E7, E9 and E10a were not run; `evaluation.json` records why. Pareto filtering is reported as a set (5 of 8 coding, 2 of 6 math), not
as a recommendation. **No expert judgement exists, so none of this shows that recommendations are good for users.**

## What changed in the application

- `app/services/benchmark_evidence.py` loads and checks the records and adds results to Model Pool entries.
- `model_intel/bridge.py` adds the records to the existing evidence store when `BENCHMARK_EVIDENCE_ENABLED=true` (default off).
- `model_intel/discovery_view.py` shows the results, with two new source filters.
- The Model Pool card and model page show a table of historical results with source, version, licence, identity and status.

Scores, historical costs, tokens and (for xRouteBench) times are labelled as historical. A value a dataset lacks shows as a dash.

## Verification

| Check | Result |
|---|---|
| Offline tests | 1,092 passed, 63 skipped (60 new) |
| Tests with a throwaway local Postgres | 1,155 passed |
| Frozen files (`ER_PCR_ALGORITHM.md`, `routing_engine/*`, curated evidence) | all 32 checksums unchanged since this task began |
| 32 recorded routing decisions, evidence off and on | identical to before |
| Second full pipeline run | evidence, matching and pool files byte-identical |
| Browser checks | 16/16 new, 39/39 existing |
| Frontend | builds; lint warnings unchanged |

The catalogue was read from the development registry through read-only connections. No database was written. Nothing was committed, pushed or
deployed. No paid model call was made.

`ER_PCR_ALGORITHM.md` already had uncommitted edits from earlier work before this task; this task did not touch it.

## Open items for the team

1. **Retired models.** Evidence affects recommendations only once a model with that exact ID is a candidate. Newer benchmark runs of current models
   would be needed. Un-retiring models or renaming IDs to force a match would break the rules.
2. **Query understanding** labels most competitive-programming problems as math. Changing it would be a separate, evaluated change.
3. **Licences** for RouterBench and xRouteBench are not stated.
4. **Our own evaluation** of current candidate models, using the existing task-evaluation harness with at least 30 shared cases, is the route to
   current evidence. It needs paid model calls and was not done.
