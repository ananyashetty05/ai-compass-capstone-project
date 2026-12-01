# Six-metric evidence: implementation report

Date: 2026-12-01. Base commit `78576ac`, with uncommitted work. `ER_PCR_ALGORITHM.md` and every file in `routing_engine/` are unchanged by this task.

## Outcome

- Dated benchmark results and official prices for current models can now reach ER-PCR and change recommendations.
- **Not yet saved:** the development registry does not hold the new Epoch results or official prices. The save was blocked by a permission check, so the
  traces below matched real source data in memory against the read-only development catalogue. Save with:
  `python scripts/registry_sync.py sync epoch_ai official_docs`
- **Acceptance criterion 1 (APIMODELS) is not met.** See below.
- Operational success, instruction following and safety have **no data** for any model.

## Sources

| Source | Endpoint | Supplies | Limits |
|---|---|---|---|
| Epoch AI (new) | `https://epoch.ai/data/benchmark_data.zip` | Task success | Only Epoch's own runs are used (CC BY 4.0). Third-party files in the archive are never read: they keep other licences, and some relay Artificial Analysis |
| Official pages (extended) | OpenAI model pages, Anthropic pricing, Gemini pricing | Each provider's own list price | Six endpoints. Sarvam prices are in rupees and are not converted |
| OpenRouter (existing) | models API through the catalogue | Context window, capabilities, prices, free offerings | Not refreshed in this task; stored data dated up to 2026-12-01 |
| Artificial Analysis (existing) | `/api/v2/language/models/free` | Reference prices | The configured key returns headline indices and no individual benchmark score. No request was made in this task |
| APIMODELS | none used | Nothing | Connector built and tested with invented data, switched off |
| IFEval, IFBench, HarmBench, StrongREJECT | none | Nothing | Two searches found no usable, independently run results for the current candidates |

### APIMODELS

The rates are published only on `https://apimodels.app/reliability`; the documented API has no endpoint for them. The terms (section 6) say: "You may not
scrape, reverse-engineer or resell the Platform service itself without written permission." The page was opened to check the source **before** the
terms were read. Nothing from it was imported, and no scheduled reading exists. To enable the connector, get written permission, then set
`APIMODELS_PERMISSION_CONFIRMED=true`.

Permission alone would not change current recommendations:

- The rate describes APIMODELS' own gateway, and no candidate uses that gateway. Giving it to another provider would break the evidence rules.
- Only models with at least 200 calls **and** a rate of 98% or more are listed, so absence says nothing. Exact call counts are not published.

## Benchmark choices

These were fixed from coverage, dates and settings, before scores were read.

| Task type | Benchmark | Tasks | Why |
|---|---|---|---|
| coding | MirrorCode | 30 | The only coding test run by Epoch that covers the current candidates. Long agent tasks: rebuilding whole programs |
| math | OTIS Mock AIME 2024-2025 | 45 | Covers all six text candidates other than Sarvam, one setting each |
| reasoning | GPQA Diamond | 198 | Same coverage. ER-PCR's `reasoning` type is broader than graduate science questions |

A result is evidence only with the exact provider ID and the same developer, one result for that model and benchmark, a published scale, a 0-1 value and
a test date. It applies only to its own task type. It never reaches a `:free`, `:batch` or dated offering, or a product such as ChatGPT. If live results
cover a task type, stored research results for that task type are not used, so scores from different benchmarks are not compared.

**Reasoning settings need the team's decision.** Epoch runs a model at a named setting, often the highest. A single setting is used and recorded in
`plan`; ordinary use may score lower. The frozen specification says Artificial Analysis benchmarks are never joined across settings. This rule joins
and chooses none, but ER-PCR does not match `plan`, so the team should confirm that a single setting may represent a model ID.

## Coverage

Counts cover the 722 active catalogue models (177 more are retired): 134 have an adapter and a key, and 22 are routing candidates. No run has been
verified in this task.

| Pricing class | Models with such an offering |
|---|---|
| Free | 9 |
| Paid | 137 |
| Unknown | 583 |

A model can be in more than one class. "Paid" includes models with only a reference price.

**Epoch results:** 720 were read.

| Identity | Results |
|---|---|
| Matched (87 catalogue models) | 299 |
| Unmatched | 398 |
| Ambiguous | 23 |

167 results are eligible and give 183 records, because one model can have several exact IDs. Not used: 421 without an established identity and 132 where
a model has several results. 176 unmatched or ambiguous source models are listed for display only.

| Metric | ER-PCR use | Rankable or used for eligibility | Shown only | Out of date | Unavailable |
|---|---|---|---|---|---|
| Task success | quality | 35 | 3 | 7 (can rank, demoted one tier) | 677 |
| Operational success | reliability | 0 | 0 | 0 | 722 |
| Input and output price | cost | 129 | 4 | 2 | 587 |
| Context window | eligibility | 4 | 137 | 0 | 581 |
| Capability support | eligibility | 22 | 700 | 0 | 0 |
| Instruction following | quality | 0 | 0 | 0 | 722 |
| Safety | risk | 0 | 0 | 0 | 722 |

"Rankable" describes the evidence. A model must also be a routing candidate to be recommended.

## End-to-end proof

Run on the real pipeline; full values are in [trace.json](results/trace.json). Query: "Write a Python function that parses a CSV file", quality
prioritised. Weights: task fit 0.55, quality 0.45.

| Model | Epoch score | Evidence record | Model Pool | ER-PCR raw value | Score | Rank |
|---|---|---|---|---|---|---|
| gpt-6.2-sol | 0.7 | 0.7 | 0.7 | 0.7 | 0.7000 | 1 |
| gpt-6.2-astra | 0.67778 | 0.677778 | 0.677778 | 0.677778 | 0.6900 | 2 |
| gemini-3.8-flash | 0.38889 | 0.388889 | 0.388889 | 0.388889 | 0.5600 | 3 |

**One value changed, everything else fixed (gpt-6.2-sol):**

| Quality | Expected score change | Actual score change | Other scores | Selected |
|---|---|---|---|---|
| 0.70 to 0.10 | -0.27 | -0.27 | unchanged | gpt-6.2-sol to gpt-6.2-astra |
| 0.70 to 0.99 | +0.1305 | +0.1305 | unchanged | gpt-6.2-sol |

Tests also confirm that undated, out-of-range or mismatched results change no score, and that a gateway's rate is not given to another provider with the
same model ID.

**Recommendations, evidence bridge off and on.** Official prices are applied in both columns, so this isolates the benchmark evidence. Of ten
query-and-priority combinations, two choose a different model and one changes status only.

| Request | Off | On |
|---|---|---|
| Coding, quality | gemini-3.8-flash, insufficient evidence | **gpt-6.2-sol**, insufficient evidence |
| Coding, quality and cost | gemini-3.8-flash, insufficient evidence | **gpt-6.2-sol**, insufficient evidence |
| Math, quality | gpt-6.2-sol, insufficient evidence | gpt-6.2-sol, indistinguishable (four equal) |

"Insufficient evidence" is the frozen rival rule working as designed. Opus 5.5 has two MirrorCode settings, so it has no coding evidence, and Sarvam-105B
has none: either could still be better. Before official prices were added, no candidate in the traced coding and math requests had a cost value. On the
coding cost-first request, the cost values are now 0.384 (Gemini 3.8 Flash), 0.278 (Sol), 0.203 (Opus 5.5) and 0.127 (Astra). Sarvam's cost is still
unknown, so that request also stays "insufficient evidence".

## What changed

**Backend**

- `model_intel/epoch.py` and `apimodels.py`: new source connectors.
- `model_intel/bridge.py`, `sync.py`, `scheduler.py`: use, refresh and schedule the new evidence.
- `model_intel/official_docs.py`, `capability_registry.py`, `catalog/registry.py`, `official_model_facts.json`: read and date official prices.
- `model_intel/discovery_view.py`, `api/routes/models.py`: results, unmatched source models and the pricing filter.
- `model_metrics.py`: rebuilt around the six metrics.
- `core/config.py`, `.env.example`: the APIMODELS permission switch.

**Frontend:** the Model Pool (cards, table, sorting and comparison), discovered models, model detail pages, dashboard, evaluation table and Route Query
references.

**Removed from model records and screens:** Intelligence, Coding and Agentic indices, other general indices, cost efficiency, output speed, time to first
token and first answer token, standard-request time, response time, maximum output as a metric, benchmark run cost, and data handling as a metric. Maximum
output stays in discovered-model data but has no card field. The stored source history is untouched.

**Kept:** all six ER-PCR objectives, **including latency**. Latency is not one of the six model metrics, but it is part of the frozen algorithm, so it still
appears in decision explanations. Product facts (plans, limits, data use, availability), identity, execution and user-preference fields are also kept.

**Database:** no migration and no write to the development or production database. Saving was tested only on a temporary local database.

## Verification

| Check | Result |
|---|---|
| Baseline before this task | 1,098 passed, 63 skipped |
| Offline tests | 1,149 passed, 64 skipped |
| Temporary local Postgres | 1,213 passed |
| Browser checks, desktop, tablet and phone widths | 31 of 31. A dark-mode screenshot was also reviewed |
| Frozen files | all 32 checksums unchanged |
| 32 recorded decisions, same evidence | identical |

Older tests for removed metrics were replaced. Tests use invented source data, and no paid model call was made.

## Refresh

```bash
cd backend
python scripts/registry_sync.py sync epoch_ai official_docs   # development database only
python scripts/registry_sync.py scheduled                     # only steps that are due
python research/metric_evidence/trace.py                      # read-only proof
```

Epoch AI and official pages are due daily. Admins can also send `{"sources": ["epoch_ai"]}` to `POST /api/v1/registry/sync`. Refresh is per source; no
source offers a per-model refresh here. Nothing is fetched while a user's request is being routed. A failed or changed source keeps the last good values,
which later go out of date under the existing rules. An unchanged official price is given a new date at most about once a week.

The router reads registry evidence only when `REGISTRY_EVIDENCE_BRIDGE_ENABLED=true`. This is now set in the local, git-ignored `backend/.env` and remains
off by default elsewhere.

## Limitations and decisions

1. **The math test is close to its ceiling.** Five of the six covered candidates score 100%, so it barely separates them. Epoch's FrontierMath could
   separate them better, but choosing it after seeing these scores needs a pre-registered decision.
2. **MirrorCode differs from everyday coding.** It has 30 long agent tasks, and Sol's standard error is 0.11. The gap between Sol (0.70) and Astra (0.68)
   is much smaller than that. ER-PCR does not use uncertainty, so it still orders them.
3. **Free offerings** are found, filtered and kept separate, but ER-PCR does not treat an aggregator's zero as a verified cost. Routing uses one endpoint
   per model and prefers the provider's documented one, so a `:free` route does not compete separately.
4. **Operational success** needs at least five real requests to the exact offering through AI Compass, or a candidate that runs on a gateway with
   permitted data. Real requests may cost money.
5. **Prices:** OpenAI charges more for requests above 272K input tokens, while the stored figure is the standard short-request price. Gemini 3.8 Flash's
   price is valid until 2026-12-31. After that, the reader returns no new price until the page format is clear, and the saved price stays until the normal
   freshness limit. **It could therefore be too low for up to 90 days, so recheck it on 2027-01-01.**
6. **Context windows** come from the catalogue, which records its update date but not a separate verification date.
7. **Specification text:** section 8 of `ER_PCR_ALGORITHM.md` has older coverage figures. They were left alone because the file is frozen.
