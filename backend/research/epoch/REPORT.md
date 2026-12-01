# Epoch AI snapshot integration: report

Snapshot: `AI Models public table.csv` (3,731 rows) and `benchmark_data/` (92 files, 7,684 result rows, data up to 2026-11-30). Licence CC BY 4.0, attribution "Epoch AI". `ER_PCR_ALGORITHM.md` and `routing_engine/` are not changed.

## Outcome

- Both files are read in full and stored in the existing `registry_source_observations` table (sources `epoch_ai` and `epoch_ai_models`). No parallel registry exists.
- 167 results qualify as ER-PCR evidence (183 records, because one model can have several exact IDs). Three traces below follow real rows from file to recommendation.
- **Not yet saved to the development database.** The write was blocked earlier and is not retried. All proof ran on a disposable Postgres holding a read-only copy of the dev catalogue. To save:
  `python scripts/registry_sync.py import-epoch ../benchmark_data "../AI Models public table.csv"`
- **Reasoning is not proven end to end.** Reasoning queries route only to consumer products (`eco/claude`, `eco/chatgpt`, ...), which have no Epoch evidence. GPQA Diamond records exist for 75 offering IDs, but no reasoning query in this run reached a registry model. Only coding (2 traces) and math (1 trace) are proven.
- The files hold no operational success data. Task success is the only metric they feed.

## Files inspected

| Item | Finding |
|---|---|
| Model table | 3,731 models. Metadata only: developer, dates, accessibility, parameters, compute. Never used as evidence |
| `benchmark_metadata.csv` | Names, score column, scale, baseline, ceiling, dates and source per benchmark. Not every file is described |
| Result files | 7,684 rows. 426 have an empty "Model version" and are kept as unmatched, under `Name` |
| Identity | Version strings carry a reasoning setting suffix (e.g. `gpt-6.2-sol_max`). It is split off and recorded as `setting`; results are never moved between settings or versions |
| Third-party files | 2,233 rows were collected by Epoch from other sources and keep their own licence and method |

## Import and re-import

| Run | New | Confirmed | Closed | Rows after |
|---|---|---|---|---|
| First | 7,684 results + 3,731 model records | 0 | 0 | 11,415 |
| Second | 0 | 7,684 + 3,731 | 0 | 11,415 |

Re-import duplicates nothing and writes no history rows when nothing changed. An older snapshot is refused unless `--force` is given. Rows are closed only when a complete newer snapshot omits them.

## Matching

Exact provider ID plus agreeing developer, or Epoch's own `model_group` (verified alias). Developer-and-name matches are used for the model table only.

| | Matched | Ambiguous | Unmatched |
|---|---|---|---|
| Model table (3,731) | 207 (202 catalogue models) | 5 | 3,519 |
| Results (7,684) | 3,041 | 191 | 4,452 |

133 catalogue models have at least one result (58 are active).

## Results and ER-PCR use

| Outcome | Rows |
|---|---|
| Evidence for ER-PCR | 167 |
| Identity not established | 4,643 |
| From another source (licence, method differ) | 2,233 |
| Not the one benchmark declared for its task type | 425 |
| Several results for one model and benchmark | 132 |
| Metadata does not name the score column | 57 |
| Replaced by a newer FrontierMath version | 27 |

(Rows can fail more than one test; each is listed under its first reason.)

Declared benchmarks, fixed before scores were read: coding = MirrorCode (30 tasks), math = OTIS Mock AIME 2024-2025 (45), reasoning = GPQA Diamond (198). Records by scope: coding 32, math 76, reasoning 75. Six routing candidates have Epoch evidence. A result applies only to its exact model ID and task type, carries a 0-1 value, a test date, and its setting in `plan`.

All other benchmarks are shown, not ranked. Categories in `categories.py` are AI Compass's own reading. **ExploitBench, Cybench and BTF-3 are offensive security tests, not safety scores.** IFEval, HarmBench and StrongREJECT are not assumed: none is in the files.

Full model-by-benchmark matrix: [coverage_matrix.csv](results/coverage_matrix.csv) (133 models). Cells show the score and setting; `EVIDENCE` marks values that reach ER-PCR; `raw` marks scores without a published scale. Counts are in [proof.json](results/proof.json).

## End-to-end traces (real rows, disposable DB)

| Scope | Model | File row | Score | Evidence record | ER-PCR cell | Score / rank | Selected |
|---|---|---|---|---|---|---|---|
| coding | gpt-6.2-sol | `mirrorcode.csv`, run AysxiyQVs8SxyfUpr6ASfJ, `gpt-6.2-sol_max` | 0.7 | quality 0.7, tier 3, 2026-11-27, plan max, 30 tasks | utility 0.7, used in ranking | 0.7000 / 1 | gpt-6.2-sol |
| coding | gpt-6.2-astra | run R7MHmgZqxmYVVTvzpjvc5k | 0.67778 | quality 0.677778, 2026-10-27 | utility 0.6778 | 0.6900 / 2 | gpt-6.2-sol |
| math | claude-opus-5-5 | `otis_mock_aime_2024_2025.csv`, run LSfona7P3jCAnZFXJ2YA7F | 1.0 | quality 1.0, 2026-09-22, 45 tasks | utility 1.0 | 0.45 / 1 | claude-opus-5-5 |

Recommendation with and without the evidence bridge: coding selects gpt-6.2-sol with Epoch evidence and claude-opus-5-5 without; math selects claude-opus-5-5 both ways (status indistinguishable).

**Controlled change** (one registry value changed; all else fixed). Actual change equals weight 0.45 x delta in all six cases, other candidates unchanged. Example: gpt-6.2-sol 0.70 to 0.10 gives -0.27 and the selection moves to gpt-6.2-astra. Restored afterwards.

"Insufficient evidence" for coding is the frozen rival rule: candidates without exact Epoch results could still be better.

## Comparison with other sources

- **Artificial Analysis:** the configured key returns headline indices only, no per-benchmark scores, so no score-level comparison exists. Epoch files that relay Artificial Analysis data are third-party and excluded from evidence, which prevents double counting. No AA index is treated as task success.
- **OpenRouter / official pages:** supply price, context and capabilities. Epoch supplies none of these as evidence, and model-table fields (accessibility, parameters, compute) never become task success.
- **Existing stored research results** for a task type are not used once live Epoch evidence covers it.

## Update mechanism

Epoch publishes `benchmark_data.zip` and `all_ai_models.csv` as public downloads ("updated daily", with ETag). No push API or documented per-model endpoint was found. The importer treats supplied files as a dated snapshot. `sync_epoch` can fetch the zip on a schedule, but the live sync has not been run or verified here.

## Limitations

1. One reasoning setting represents a model (recorded in `plan`). ER-PCR does not match `plan`. The team should confirm.
2. MirrorCode has 30 tasks and standard errors near 0.11; ER-PCR ignores uncertainty. OTIS Mock AIME is near ceiling.
3. GPQA reasoning evidence cannot affect consumer-product routes.
4. Benchmark scores here are Epoch's own runs of benchmark questions; the underlying benchmark terms were not reviewed for redistribution. Check them before republishing data.
5. The model page does not yet show the Epoch model record or an all-results table (not built).

## Reproduce

```bash
cd backend
python scripts/registry_sync.py import-epoch ../benchmark_data "../AI Models public table.csv"   # dev DB
python research/epoch/prove_snapshot.py ../benchmark_data "../AI Models public table.csv"        # disposable DB only (TEST_DATABASE_URL)
pytest tests/test_metric_sources.py
```
