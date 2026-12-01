"""Import the supplied APIMODELS snapshot into a DISPOSABLE Postgres that holds a read-only copy of the development catalogue, then prove the path and audit coverage.

    TEST_DATABASE_URL=postgresql://...disposable... python research/apimodels/prove_snapshot.py [snapshot.md]     # from backend/

The development and production databases are only READ (through connections forced read-only), and only the catalogue and registry tables are copied: no user
data. TEST_DATABASE_URL must be a different database from every one in backend/.env. Writes: results/ next to this file.
"""
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests"), str(BACKEND / "scripts")]
import db_safety
import psycopg
from dotenv import dotenv_values
from psycopg.types.json import Jsonb

env = dotenv_values(BACKEND / ".env")
target = (__import__("os").environ.get("TEST_DATABASE_URL") or "").strip()
problem = db_safety.violation(target, db_safety.protected_targets(BACKEND / ".env"))
if problem or not target:
    raise SystemExit(f"Refusing: {problem or 'TEST_DATABASE_URL is not set'}. Nothing was run.")
dev = (env.get("REGISTRY_DEV_DATABASE_URL") or "").strip()          # only READ here, through a read-only connection
if not dev:
    raise SystemExit("REGISTRY_DEV_DATABASE_URL is not set. Nothing was run.")
snapshot = Path(sys.argv[1]) if len(sys.argv) > 1 else BACKEND / 'app' / 'data' / 'snapshots' / 'apimodels_2026-12-02.md'

# ── 1. disposable database: schema + a read-only copy of the catalogue and registry ──
with psycopg.connect(target, prepare_threshold=None, autocommit=True) as c:
    for f in sorted((BACKEND / "migrations").glob("*.sql")):
        c.execute(f.read_text())
    c.execute("SET session_replication_role = replica")
    copied = {}
    with psycopg.connect(dev, prepare_threshold=None) as src:
        src.read_only = True
        names = [r[0] for r in src.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND (tablename LIKE 'catalog\\_%' OR tablename LIKE 'registry\\_%')").fetchall()]
        for name in sorted(names):
            if c.execute("SELECT to_regclass(%s)", (f"public.{name}",)).fetchone()[0] is None:
                continue
            kinds = dict(src.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (name,)).fetchall())
            columns = [r[0] for r in src.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position", (name,)).fetchall()]
            mine = {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (name,)).fetchall()}
            columns = [x for x in columns if x in mine]
            where = " WHERE source_id NOT IN ('apimodels_snapshot')" if name == "registry_source_observations" else ""
            rows = src.execute(f"SELECT {', '.join(columns)} FROM {name}{where}").fetchall()
            if rows:
                c.cursor().executemany(f"INSERT INTO {name} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))}) ON CONFLICT DO NOTHING",
                                       [tuple(Jsonb(v) if kinds[col] in ("jsonb", "json") and v is not None else v for col, v in zip(columns, row)) for row in rows])
            copied[name] = len(rows)
    c.execute("SELECT setval(pg_get_serial_sequence('registry_source_observations','observation_id'), COALESCE((SELECT max(observation_id) FROM registry_source_observations), 0) + 1, false)")
print("copied (read-only) from the development catalogue:", {k: v for k, v in copied.items() if v})

from app.core.config import settings
settings.DATABASE_URL, settings.POOL_SOURCE = target, "registry"
settings.CATALOG_PERSISTENCE_ENABLED = settings.REGISTRY_INTELLIGENCE_ENABLED = settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = True
settings.BENCHMARK_EVIDENCE_ENABLED = True
from app.services import model_metrics
import dataclasses
from app.services.model_intel import apimodels_snapshot as A, bridge, sync
from app.services.model_intel.store import RegistryStore
from app.services.routing_engine import pipeline

store = RegistryStore(target)
count = lambda sql: psycopg.connect(target).execute(sql).fetchone()[0]


# ── 2. import twice, then an older snapshot ──
SRC = "('apimodels_snapshot')"
first = sync.import_apimodels_snapshot(store, snapshot)
rows_after_first = count(f"SELECT count(*) FROM registry_source_observations WHERE source_id IN {SRC}")
second = sync.import_apimodels_snapshot(store, snapshot)
rows_after_second = count(f"SELECT count(*) FROM registry_source_observations WHERE source_id IN {SRC}")
older = Path("/tmp/_apimodels_older.md"); older.write_text(snapshot.read_text().replace("2026-12-02", "2026-11-01"))
older_result = sync.import_apimodels_snapshot(store, older); older.unlink()
print("first :", {k: first.get(k) for k in ("status", "snapshot_date", "listed", "matched", "ambiguous", "unmatched", "observations_new")})
print("second:", {k: second.get(k) for k in ("status", "observations_new", "observations_confirmed")}, "| rows", rows_after_first, "->", rows_after_second, "| older snapshot:", older_result["status"])

# ── 3. coverage ──
catalogue = store.catalog_index()
names, ids = {e.canonical_key: e.name for e in catalogue}, {e.canonical_key: list(e.offering_ids) for e in catalogue}
observed = store.current_observations()
mine = [o for o in observed if o["source_id"] == A.SOURCE_ID]
by_status = Counter(o["match_status"] for o in mine)
by_category = {c: Counter(o["match_status"] for o in mine if o["observation"]["category"] == c) for c in A.CATEGORIES}
matched_keys = {o["canonical_key"] for o in mine if o["match_status"] == "matched"}
records = A.to_records(mine, ids, names)
bridge.reset_cache()
merged = bridge.merged_store({}, store=store)
rows_out = []
for o in sorted(mine, key=lambda x: (x["observation"]["category"], x["name"])):
    got = [i for i in (A.offering_ids(o["name"], names.get(o["canonical_key"], ""), ids.get(o["canonical_key"], [])) if o["canonical_key"] else [])]
    rows_out.append({"category": o["observation"]["category"], "source_name": o["name"], "percent": o["observation"]["success_percent"], "status": o["match_status"], "canonical_key": o["canonical_key"],
                     "basis": o["match_basis"], "offering_ids_with_evidence": "; ".join(got),
                     "er_pcr": "reliability evidence (documented, dated)" if got else "stored only: " + ("ambiguous, nothing attached" if o["match_status"] == "ambiguous" else "not a catalogue model" if o["match_status"] == "unmatched" else "no offering id carries this exact name")})
with open(Path(__file__).parent / "results" / "match_report.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows_out[0])); w.writeheader(); w.writerows(rows_out)
proof = {"import": {"first": first, "second": second, "older": older_result, "rows_after_first": rows_after_first, "rows_after_second": rows_after_second},
         "catalogue_models_inspected": len(catalogue), "parsed_by_category": dict(Counter(o["observation"]["category"] for o in mine)), "by_status": dict(by_status),
         "by_category_status": {c: dict(v) for c, v in by_category.items()}, "catalogue_models_with_evidence": len(matched_keys),
         "catalogue_models_without_observation": len(catalogue) - len(matched_keys), "records_stored": len(mine),
         "evidence_records": sum(len(v) for v in records.values()), "offering_ids_with_evidence": len(records),
         "stored_only": [r for r in rows_out if r["er_pcr"].startswith("stored only")][:100], "traces": [], "controlled_change": []}

# ── 4. traces: source row -> parsed -> registry row -> EvidenceRecord -> Reliability cell -> score -> recommendation ──
from app.services.routing_engine import scoring, understanding, preferences
from tests.engine_helpers import mk
settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = True
def run(query, flag=True):
    settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = flag; bridge.reset_cache()
    return pipeline.run(pipeline.PipelineRequest(query=query, weight_overrides={"reliability": 10}), saved_weights=None, user_id=None, observed_loader=lambda i: {}, learning_loader=lambda *a: {}, usage_loader=lambda i: {})
source_lines = {l.split("|")[1].strip(): l for l in snapshot.read_text().splitlines() if l.startswith("|") and "%" in l}
def trace(label, model_id, source_name, res=None):
    o = next(x for x in mine if x["name"] == source_name)
    rec = next(r for r in merged[model_id] if "APIMODELS" in r.source)
    p = understanding.analyze("Write a Python function that sorts a list of records.", None)
    cell = scoring.score_candidates([mk(model_id, q=None, rel=None)], p, preferences.resolve(p, weight_overrides={"reliability": 10}), evidence_store=merged)[0][0]
    t = {"label": label, "1_source_row": source_lines[source_name].strip(), "2_parsed": {k: o["observation"][k] for k in ("name", "category", "success_percent", "unit", "gateway", "window_days", "snapshot_date", "sample_size", "window_start", "window_end", "provenance")},
         "3_registry_row": {k: o[k] for k in ("source_id", "external_id", "canonical_key", "match_status", "match_basis")},
         "4_evidence_record": {k: getattr(rec, k) for k in ("metric", "value", "unit", "tier", "model_id", "date", "scope", "kind", "sample_size", "method", "source", "url")},
         "5_reliability_cell": {"utility": cell.utilities["reliability"], "raw_value": cell.evidence["reliability"].raw_value, "status": cell.evidence["reliability"].status, "used_in_ranking": cell.evidence["reliability"].used_in_ranking}}
    if res is not None:
        c = next(x for x in res.candidates if x.model_id == model_id)
        t["6_router"] = {"reliability_weight": c.score_weights.get("reliability"), "score": c.robust_score, "rank": c.rank, "selected": res.selection.selected_model_id, "status": res.selection.decision_status}
    proof["traces"].append(t)
QUERY = "Write a Python function that parses a CSV file"
res = run(QUERY)
cands = {c.model_id: c for c in res.candidates}
proof["pipeline"] = {"query": QUERY, "selected": res.selection.selected_model_id, "status": res.selection.decision_status,
                     "candidates": {m: {"reliability_utility": c.evidence["reliability"].raw_value, "used": c.evidence["reliability"].used_in_ranking, "score": c.robust_score} for m, c in cands.items()},
                     "without_apimodels_selected": None}
for model_id, source_name in (("gpt-6.2-astra", "GPT-6.2 Astra"), ("gemini-3.8-flash", "Gemini 3.8 Flash")):
    if model_id in cands: trace("routing candidate, full pipeline", model_id, source_name, res)
for model_id, source_name in (("openai/gpt-6.1-sol", "GPT-6.1 Sol"), ("openai/gpt-5.5", "GPT-5.5"), ("anthropic/claude-sonnet-4.6", "Claude Sonnet 4.6"), ("elevenlabs_placeholder", "")):
    if model_id in merged and len(proof["traces"]) < 5: trace("catalogue model, scoring layer", model_id, source_name)
# controlled change: one stored percentage, nothing else
def set_pct(external_id, pct):
    with psycopg.connect(target, autocommit=True) as w:
        w.execute("UPDATE registry_source_observations SET observation = jsonb_set(observation, '{success_percent}', to_jsonb(%s::float)) WHERE source_id='apimodels_snapshot' AND external_id=%s AND superseded_at IS NULL", (pct, external_id))
for model_id, source_name, category in (("gpt-6.2-astra", "GPT-6.2 Astra", "language"), ("gemini-3.8-flash", "Gemini 3.8 Flash", "language")):
    if model_id not in cands: continue
    before = {m: c.robust_score for m, c in cands.items()}
    for pct in (50.0, 100.0):
        set_pct(f"{category}|{source_name}", pct)
        changed = run(QUERY)
        after = {c.model_id: c.robust_score for c in changed.candidates}
        w = next(c for c in changed.candidates if c.model_id == model_id).score_weights["reliability"]
        published = cands[model_id].evidence["reliability"].raw_value
        proof["controlled_change"].append({"model": model_id, "stored_percent": pct, "published": published, "weight": w, "expected_change": w * (pct / 100 - published),
                                           "actual_change": after[model_id] - before[model_id], "others_unchanged": all(after[m] == v for m, v in before.items() if m != model_id),
                                           "selected": changed.selection.selected_model_id})
    set_pct(f"{category}|{source_name}", next(o for o in mine if o["name"] == source_name)["observation"]["success_percent"])
bridge.reset_cache()
proof["pipeline"]["without_apimodels_selected"] = run(QUERY, False).selection.selected_model_id
json.dump(proof, open(Path(__file__).parent / "results" / "proof.json", "w"), indent=2, default=str)
print(json.dumps({k: v for k, v in proof.items() if k not in ("stored_only", "traces", "controlled_change", "import")}, indent=1, default=str)[:3000])
for t in proof["traces"]: print("---", t["label"], t["4_evidence_record"]["model_id"], "|", t["1_source_row"], "|", t["4_evidence_record"]["value"], "->", t["5_reliability_cell"], t.get("6_router"))
for c in proof["controlled_change"]: print(c)
