# External model sources: Artificial Analysis and OpenRouter

How external model data enters AI Compass, what it may affect, and how to run it. The ranking specification is `ER_PCR_ALGORITHM.md`; nothing here changes it.

## Data flow

```
OpenRouter public model list ── catalogue source "openrouter" ──► catalogue (catalog_models, catalog_offerings)
                                                                     │  offering.facts = values as received
                                                                     └─► step "openrouter_observations" ─┐
Artificial Analysis API (key) ─ aa_client ─ normalize (identity) ─► registry_benchmarks, registry_pricing_history ├─► registry_source_observations
                                                                                                          ┘   (every listing, with history)
catalogue + observations ─► discovery_view ─► GET /api/v1/models/discovered ─► Model Pool "Discovered models"   (display only)
catalogue + verified capabilities ─► registry_discovery ─► hard-constraint filtering ─► ER-PCR                  (candidates, unchanged rules)
registry facts ─► model_intel/bridge ─► EvidenceRecord ─► ER-PCR                                                (compatible evidence only)
```

## Separate states

| State | Meaning |
|---|---|
| Discovered | A source lists it. |
| Published | The existing catalogue publication rules accept it. |
| Adapter and key | An adapter exists and a server key is configured. No test call is made; account limits are not checked. |
| Execution verified | A validated inference verification or a successful logged request exists. |
| Routing candidate | Published with a verified capability. Each request still applies every eligibility rule. |

"Listed by 2+ sources" says only that two external sources list the model. Artificial Analysis data never verifies a capability.

## Identity

An exact identifier or exact developer-and-name match attaches an Artificial Analysis listing. A model listed once per reasoning setting gets its **price only**, and only
under the strict rule in `normalize.family_prices`. Anything else stays an unmatched listing, shown separately. Models are never merged by similar display names.
Each OpenRouter route (including `:batch` and `:free`) keeps its exact ID. Prices from different sources stay side by side and are never averaged; a difference between
standard routes is flagged.

## What reaches ER-PCR

| Objective | From these sources |
|---|---|
| Task fit | Existing verified capabilities only. OpenRouter parameters are third-party claims and verify nothing. |
| Quality | Epoch AI's own dated benchmark runs (coding, math, reasoning), under the rules in `model_intel/epoch.py`. Any other benchmark needs a verified scale and task scopes recorded in its definition; no AA index has them. |
| Cost | Each provider's own list price, now also read from OpenAI, Anthropic and Google pages (`official_docs.py`), goes to that provider's endpoint only; the frozen scorer estimates the request cost. Also `bridge.usage_cost_records`: median token counts **measured** on at least 5 successful requests in 30 days, priced with a reference price, only when the endpoint has no list price. A price per million tokens is never passed to the scorer. |
| Latency | Nothing from these sources. Time to first token, tokens per second and AA's computed standard-request time stay in the registry as history and are not shown as model metrics. Only measured end-to-end telemetry or a curated evidence record supplies latency. |
| Reliability | Nothing yet. APIMODELS figures need written permission, and would apply only to that gateway's own offering (`apimodels:<id>`). |
| Risk | Nothing. |

**Pre-existing behaviour, unchanged:** the scorer already estimates a per-request cost from an endpoint's *own* published list price and the query's *estimated* token
counts (`filtering.estimate_request_cost`, used by `cells.py` and the cost constraint). That is part of the frozen engine, not of these sources' bridge.

**Specification note:** `ER_PCR_ALGORITHM.md` (section 3) still describes two bridge estimates, `completion_time_v1` and `reference_request_cost_v1`, that have since
been removed. The specification was not edited during this change; its authors should decide how to update that text.

## Artificial Analysis benchmark definitions (read 2026-12-01; code: `model_intel/aa_benchmarks.py`)

| AA metric | Verified scale | Task applicability stated | ER-PCR treatment |
|---|---|---|---|
| Intelligence Index (v5.0.2) | None stated; direction not stated | Describes a synthesis of knowledge work, coding, science and general evaluations (25% each), text-based and English; "may not apply directly to every use case". No mapping to query task types | Shown only |
| Coding Index, Agentic Index | None | Not defined; AA states it no longer publishes them (API field always null) | Shown only if relayed; never ranks |
| Economics, Engineering, Finance and Accounting, Healthcare and Medical, Legal, Strategy and Ops | None stated; direction not stated | Professional-domain capability indices, with the same limitation note. No mapping to query task types | Shown only |

Sources: the AA intelligence-benchmarking and capability-indexes methodology pages and the Data API docs. Ranking one needs a documented scale **and** a justified task mapping, recorded with its source in `registry_metric_definitions`. That is a research decision; none has been made.

## Unregistered OpenRouter developers

A listing whose namespace is not registered is kept as an **unmatched listing** (catalogue source state, then `registry_source_observations`) and shown under "Unmatched OpenRouter listings". It is never a catalogue model, executable or routable. A namespace is a claim, not proof of the developer. To add a developer, an administrator registers it with its official domains (`POST /api/v1/catalog/developers`) after checking official evidence, then refreshes.

## What a route query says

`engine.candidates[].evidence[objective].use` is ranks, rankable, display_only or unknown (with demotion stated). Cost cells also carry `basis`: access-class utility (not a price), estimated request cost, estimate from measured usage, recorded request cost, or none. No cell is a measured request cost: billed amounts are not collected.

## Configuration (`backend/.env`; never commit it)

| Setting | Needed for |
|---|---|
| `ARTIFICIAL_ANALYSIS_API_KEY` | AA sync. The free tier allows 100 requests a day; one sync used 4. |
| `OPENROUTER_API_KEY` | Not needed for discovery (public list). Used only to execute models or for evaluations. |
| `CATALOG_PERSISTENCE_ENABLED=true` | The stored catalogue. |
| `REGISTRY_INTELLIGENCE_ENABLED=true` | Registry sync, observations and reference prices. |
| `REGISTRY_EVIDENCE_BRIDGE_ENABLED=true` | Lets compatible registry evidence reach routing. Off by default. |
| `APIMODELS_PERMISSION_CONFIRMED=true` | Only with APIMODELS' written permission: its terms forbid scraping. Off by default, and no request is made while it is off. |
| `POOL_SOURCE` | Default `registry`. The Model Pool keeps the curated approved list; discovered models appear in their own section of that page. |
| `REGISTRY_ADMIN_TOKEN`, `CRON_SECRET` | Protect manual and scheduled refresh. |

## Migration

`migrations/20261202_registry_source_observations.sql` adds one table and changes nothing else. It requires the earlier registry migrations. Reverse it with
`DROP TABLE IF EXISTS registry_source_observations;`. Without it, ingestion still works and reports the table as missing; unmatched listings are then not kept.
It has been applied to the development branch only.

## Refreshing

No routing request contacts a source. The two existing schedules do the work: `/api/v1/catalog/cron` (OpenRouter and other catalogue sources) and
`/api/v1/registry/cron` (AA, observations, provider data, Epoch AI, official pages and prices). Manual, admin token required:

```
POST /api/v1/catalog/refresh?source=openrouter            (add &dry_run=true to preview)
POST /api/v1/registry/sync
```

From a terminal, always against the development branch (the script refuses the primary database):

```
python scripts/registry_sync.py migrate
python scripts/registry_sync.py sync artificial_analysis openrouter_observations
python scripts/registry_sync.py sync epoch_ai official_docs
# supplied Epoch snapshot (benchmark_data folder or zip, plus the model table); dev database only
python scripts/registry_sync.py import-epoch ../benchmark_data "../AI Models public table.csv"
# supplied APIMODELS 30-day success-rate table (gateway-specific, manually captured); dev database only
python scripts/registry_sync.py import-apimodels app/data/snapshots/apimodels_2026-12-02.md
```

A failed source leaves other sources' data in place. A price or benchmark change keeps the old row. Listings are closed only after a complete response.

## Attribution

Show "Artificial Analysis (https://artificialanalysis.ai)" wherever its data appears; the API response and Model Pool do. Epoch AI's data is CC BY 4.0: keep its name, link and licence wherever its results appear. Check all sources' current terms before public use.

## Limitations

* Matching is deliberately strict, so most AA listings are unmatched.
* Some developers have two catalogue records for one model name; they are not merged automatically.
* OpenRouter listings from unregistered developers are inspectable but are not catalogue models.
* The AA free tier did not return an OpenRouter model ID on any of 771 rows on 2026-12-01, so AA-to-OpenRouter matching relies on developer and exact name.
* A relayed AA index is no longer rescaled into a 0-1 quality value.
* Cached-token prices are stored but not used for per-request cost: the execution log does not say which tokens were cached.
* Cost from measured usage reflects past requests' sizes, not the current query's, and is not comparable one-to-one with estimated list-price costs.

## One metric record for every screen

`services/model_metrics.py` builds the record shown by the Model Pool, Model Inspect, Dashboard, Evaluation, Best Match and Explanation (`metrics` on model
entries, `engine.model_metrics` on a routing response). A value has a unit, source and date; a gap has a reason. Token prices are shown per 1K (per-million
/ 1,000), input and output separately, with every provider offering listed. It holds **six metrics only**: task success, operational success, cost, context window, capability
support, and instruction following and safety. Values say how ER-PCR may use them (can rank, checks eligibility, shown only, out of date). Task results come
from the same evidence store ER-PCR reads. General indices, speed figures and cost efficiency are no longer model metrics; their stored history is kept.
Details, coverage and proof: `research/metric_evidence/REPORT.md`.

## Fallbacks

`services/fallback_plan.py` reads them from one decision's ranking (`engine.fallback_plan`). Equal candidates share a position. No screen shows a standing
fallback number. The registry's internal `fallback_priority` (the approved-list position) remains only as the paper's late tie-break (§3.5.3).
