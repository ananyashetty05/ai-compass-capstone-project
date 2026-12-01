# APIMODELS operational success snapshot: report

Snapshot captured 2026-12-02, supplied by the project owner (not scraped, not re-verified). `ER_PCR_ALGORITHM.md` and `routing_engine/` are unchanged (all 32 checksums match).

## Outcome

- All 76 supplied rows are parsed and stored as dated observations in the existing `registry_source_observations` table (source `apimodels_snapshot`). No new table, migration, model or offering.
- 39 rows match an existing catalogue model exactly. They become 45 reliability `EvidenceRecord`s (one per provider id that carries the exact name) and reach the ER-PCR Reliability objective through the existing bridge.
- **Row count:** the brief says 96 entries; the file holds **76** (21 image, 10 video, 33 language, 10 audio, 2 embedding). All 76 are kept.
- **Not yet written to the dev database.** The write was denied by the sandbox, and I did not retry it. All proof below ran on a disposable Postgres holding a read-only copy of the dev catalogue. See "To save".

## Matching (899 catalogue models inspected)

Exact name (case, spaces, punctuation and a leading "Developer:" ignored) or exact provider model id only. No alias table exists for this source, so there are 0 verified-alias matches, and no fuzzy matching is used.

| Category | Rows | Matched | Ambiguous | Unmatched |
|---|---|---|---|---|
| Language | 33 | 30 | 2 | 1 |
| Image | 21 | 4 | 0 | 17 |
| Video | 10 | 0 | 0 | 10 |
| Audio | 10 | 3 | 0 | 7 |
| Embedding | 2 | 2 | 0 | 0 |
| **Total** | **76** | **39** | **2** | **35** |

- **Ambiguous (left unattached):** Claude Opus 5.5 and Claude Sonnet 5.5. The catalogue holds two records for each (`anthropic:claude-opus-5-5` and `anthropic:claude-5.5-opus`, and the Sonnet pair). This is the known duplicate-record limitation. **The approved candidate claude-opus-5-5 therefore has no APIMODELS value.** Merging the duplicates, or naming one record as canonical, would fix it; that is a decision for the team.
- **Unmatched:** 35 rows with no catalogue model of that exact name, including Qwen3.8 Max and all 10 video models. Several are close to a catalogue name but not exact (for example "Nanobanana2" against "Nano Banana 2 (Gemini 3.1 Flash Image)"). They stay unmatched.
- **Catalogue models with no APIMODELS observation:** 860 of 899.
- Full row-by-row report: [match_report.csv](results/match_report.csv).

## What is stored and shown

Per row: source name exactly as supplied, category, percentage as supplied (99.5 means 99.5%), unit percent, source APIMODELS, URL, gateway `apimodels`, window 30 days, snapshot date, provenance "manually supplied snapshot (not a live feed, not scraped)", methodology and limits.

**Unknown, stored as unknown:** reporting period start and end, sample size.

In ER-PCR the value is a 0-1 fraction (0.995), unit "0-1 gateway success rate over 30 days", the unit the existing APIMODELS connector already used, so the backend and frontend agree. The Model Pool's Operational success row shows the value, "APIMODELS gateway (manually supplied snapshot)", the verified date, and the method text: 30-day gateway rate, snapshot date, reporting period unknown, sample size unknown. The note says it is not the model's own reliability, the developer's uptime or answer correctness.

## ER-PCR eligibility

- **Eligible (39 rows, 45 records):** tier T2 (documented by an identifiable source), dated 2026-12-02, kind telemetry. Existing rules rank T2 records. The existing 30-day telemetry window applies, so they go **stale after 2027-01-01** and drop one tier.
- **Stored but not attached (37 rows):** 35 unmatched and 2 ambiguous. Not a routing offering or no single identity.
- Not given to `:batch`, `:free` or dated variants, or to a neighbouring version (One 1.1 never gets One's value).

### The scope caveat

APIMODELS measures its own gateway. Evidence in ER-PCR is keyed to a model id, so the figure now counts for that model's provider ids even though AI Compass calls the provider directly, not through APIMODELS. The record names the gateway and its limits everywhere. If the team decides a gateway rate should not count for a direct offering, set `REGISTRY_EVIDENCE_BRIDGE_ENABLED=false`, or remove the `apimodels_snapshot` line in `bridge.py`. The earlier connector kept it under `apimodels:<id>` and never attached it; the snapshot importer does not.

## End-to-end traces (disposable DB, real catalogue)

Query "Write a Python function that parses a CSV file", reliability prioritised (weight 0.45).

| Model | Source row | Record | Reliability cell | Score | Rank |
|---|---|---|---|---|---|
| gpt-6.2-astra | `\| GPT-6.2 Astra \| 99.0% \|` | 0.99, T2, 2026-12-02 | 0.99, used in ranking | 0.8305 | 1, selected |
| gemini-3.8-flash | `\| Gemini 3.8 Flash \| 98.4% \|` | 0.984 | 0.984, used | 0.8278 | 2 |
| openai/gpt-6.1-sol (scoring layer) | `\| GPT-6.1 Sol \| 99.8% \|` | 0.998 | 0.998, used | n/a (not a candidate) | |
| openai/gpt-5.5 (scoring layer) | `\| GPT-5.5 \| 99.3% \|` | 0.993 | 0.993, used | n/a | |

The other three candidates (claude-opus-5-5, gpt-6.2-sol, sarvam-105b) have no value (score 0.385 each). With the evidence off, claude-opus-5-5 is selected; with it on, gpt-6.2-astra is selected (status "insufficient evidence", the frozen rival rule).

**One stored percentage changed, all else fixed:** actual score change equals 0.45 x the change in all four cases, other candidates unchanged. For example gpt-6.2-astra 99.0 to 50.0 gives -0.2205 and the selection moves to gemini-3.8-flash. Values restored afterwards. Raw output: [proof.json](results/proof.json).

## Import and repeat

| Run | New | Confirmed | Rows after |
|---|---|---|---|
| First | 76 | 0 | 76 |
| Second | 0 | 76 | 76 |
| Older snapshot (2026-11-01) | refused | | 76 |

A newer snapshot closes superseded rows and keeps them as history. A changed value adds a new row and closes the old one. Nothing is deleted. There is no scraping and no automated refresh: the connector in `apimodels.py` is unchanged and stays off.

## Tests

`tests/test_apimodels_snapshot.py`: 9 tests (parsing all categories and values, exact and ambiguous matching, provenance and unknowns, record scope, router and Model Pool agreement, bridge off, repeat import and older-snapshot refusal). Full offline suite: **1,171 passed, 64 skipped**. The Postgres-backed suite and frontend build were not re-run.

## Files

- New: `app/services/model_intel/apimodels_snapshot.py`, `app/data/snapshots/apimodels_2026-12-02.md`, `tests/test_apimodels_snapshot.py`, `research/apimodels/{prove_snapshot.py, REPORT.md, results/}`
- Changed: `model_intel/bridge.py`, `model_intel/sync.py`, `scripts/registry_sync.py`, `MODEL_SOURCES.md`
- No migration. The existing `registry_source_observations` table (migration 20261202) is used.

## Terms

APIMODELS' terms bar scraping or reselling the platform without permission. This snapshot was copied by hand and nothing was fetched, but check that the terms allow showing these figures before any public use.

## To save

```bash
cd backend
python scripts/registry_sync.py import-apimodels app/data/snapshots/apimodels_2026-12-02.md
```
The script refuses to run while `DATABASE_URL` equals `REGISTRY_DEV_DATABASE_URL`. I had set them equal so the local app reads the dev branch. Put the original `DATABASE_URL` back in `backend/.env` for this command, then switch again.

## Update (same day): duplicate catalogue records

Claude Opus 5.5 and Claude Sonnet 5.5 each have two catalogue records of one developer with exactly the same name. They are now treated as one model listed twice: the figure applies to each record's own provider ids, and the row records `also_keys`. Result in the dev branch: **41 matched, 0 ambiguous, 35 unmatched; 43 catalogue entries show a value**. Claude Opus 5.5 shows 99.5% and Claude Sonnet 5.5 shows 99.8% on both records. Different developers sharing a name stay ambiguous. The earlier 76 rows were closed and kept as history.
