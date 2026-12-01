# Research benchmark integration

Downloads four public routing datasets, audits them, matches their models to the AI Compass catalogue by provider ID, and turns a held-in part into
quality evidence for the unchanged ER-PCR router. Results: [audit](../results/benchmark_integration/audit.md),
[report](../results/benchmark_integration/REPORT.md), [evaluation numbers](../results/benchmark_integration/evaluation.json).

## Reproduce

From `backend/`. About 3 GB is downloaded and about 9.4 GB used on disk. No API key or database is needed.

```bash
python -m pip install -r requirements.txt -r research/benchmarks/requirements.txt
python -m research.benchmarks.pipeline                  # all steps
python -m research.benchmarks.pipeline --from extract   # skip the download check
python -m pytest -q tests/test_benchmark_evidence.py
```

| Step | Command (`python -m research.benchmarks.<step>`) | Writes |
|---|---|---|
| download and verify | `download` | `research/data/raw/<dataset>/` and `_download.json` (URL, size, SHA-256, date) |
| normalise, count removals | `extract` | `research/data/processed/` |
| match models | `reconcile` | `generated/reconciliation.json` |
| query-level partitions | `splits` | `research/data/processed/splits.json` |
| evidence and Model Pool facts | `build_evidence` | `app/data/benchmarks/`, `generated/evidence_queries.json` |
| audit | `audit` | `research/results/benchmark_integration/audit.{json,md}` |
| evaluate ER-PCR | `evaluate` | `research/results/benchmark_integration/evaluation.json` |

`research/data/` is git-ignored. Dataset revisions are pinned in `manifest.py`.

**Catalogue snapshot.** Reconciliation reads the committed `generated/catalogue_snapshot.json`, so it reproduces without a database. Refresh it after the
catalogue changes with `python -m research.benchmarks.catalogue --from-dev` (read-only, development registry only), then rerun from `reconcile`. A newer
snapshot can change which models match.

## Turning it on

The Model Pool shows the results whenever the persisted registry is available. The router uses the quality records only with
`BENCHMARK_EVIDENCE_ENABLED=true` (default off).

## Rules for evidence

Declared in the header of `build_evidence.py` and checked again by `app/services/benchmark_evidence.py`: quality only; coding and math only; exact
provider IDs; one source per task type with the same questions for every model; at least 30 questions; no result with more than 5% empty answers; no
source with a demonstrably faulty scorer.

## Data handling

Downloads are treated as untrusted. RouterBench ships pickle files: they are opened only through `safe_pickle.py`, which allows pandas and numpy data
constructors and refuses everything else. `routerbench_raw.pkl` is checksummed and never opened.

RouterBench and xRouteBench state no data licence. Only aggregate figures derived from them are in the repository. Confirm the terms with the authors
before publishing or redistributing those figures.
