"""Import the supplied Epoch AI files into a DISPOSABLE Postgres that holds a read-only copy of the development catalogue, then prove the path and audit coverage.

    TEST_DATABASE_URL=postgresql://...disposable... python research/epoch/prove_snapshot.py <benchmark_data folder|zip> <AI models CSV>     # from backend/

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
from registry_sync import dev_dsn
dev = dev_dsn(env.get("REGISTRY_DEV_DATABASE_URL", ""), env.get("DATABASE_URL", ""))
snapshot, table_path = Path(sys.argv[1]), Path(sys.argv[2])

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
            where = " WHERE source_id NOT IN ('epoch_ai','epoch_ai_models','apimodels')" if name == "registry_source_observations" else ""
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
from app.services.model_intel import bridge, discovery_view, epoch, epoch_models, sync
from app.services.model_intel.store import RegistryStore
from app.services.routing_engine import pipeline

store = RegistryStore(target)
count = lambda sql: psycopg.connect(target).execute(sql).fetchone()[0]

# ── 2. import, twice, then an OLDER snapshot ──
first = sync.import_epoch_snapshot(store, snapshot, table_path)
rows_after_first = count("SELECT count(*) FROM registry_source_observations WHERE source_id IN ('epoch_ai','epoch_ai_models')")
second = sync.import_epoch_snapshot(store, snapshot, table_path)
rows_after_second = count("SELECT count(*) FROM registry_source_observations WHERE source_id IN ('epoch_ai','epoch_ai_models')")
history = count("SELECT count(*) FROM registry_source_observations WHERE source_id IN ('epoch_ai','epoch_ai_models') AND superseded_at IS NOT NULL")
print("first import :", {k: first.get(k) for k in ("status", "listed", "matched", "data_up_to", "observations_new", "observations_confirmed")}, "model table:", first["model_table"])
print("second import:", {k: second.get(k) for k in ("status", "observations_new", "observations_confirmed", "observations_closed")}, "| rows", rows_after_first, "->", rows_after_second, "| history rows", history)

# ── 3. the stored rows -> evidence ──
observations = store.current_observations()
mine = [o for o in observations if o["source_id"] == epoch.SOURCE_ID]
tables = [o for o in observations if o["source_id"] == epoch_models.SOURCE_ID]
assessed = epoch.assess(mine)
index = {e.canonical_key: list(e.offering_ids) for e in store.catalog_index()}
records = epoch.to_records(mine, index)
merged = bridge.merged_store({}, store=store)
bridge.reset_cache()
assert {k: [(r.value, r.scope, r.date) for r in v] for k, v in records.items()} == {k: [(r.value, r.scope, r.date) for r in v if r.source.endswith("CC BY 4.0)") and "Epoch" in r.source] for k, v in merged.items() if any("Epoch" in r.source for r in v)}, "the bridge and the importer disagree"

QUERIES = {"coding": ["Write a Python function that parses a CSV file"], "math": ["Prove that the square root of 2 is irrational"],
           "reasoning": ["Analyse this argument step by step and justify whether its conclusion follows from its premises", "Reason step by step about why the sky is blue and justify each step"]}


def run(query, weights, flag=True):
    settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = flag
    bridge.reset_cache()
    return pipeline.run(pipeline.PipelineRequest(query=query, weight_overrides=weights), saved_weights=None, user_id=None, observed_loader=lambda i: {},
                        learning_loader=lambda *a: {}, usage_loader=lambda i: {})


def source_row(file, run_id):
    z = __import__("zipfile").ZipFile(io.BytesIO(epoch.read_snapshot(snapshot)))
    for r in csv.DictReader(io.StringIO(z.read(file).decode("utf-8-sig"), newline="")):
        if (r.get("id") or "").strip() == run_id:
            return {k: v for k, v in r.items() if k in ("Model version", "mean_score", "Best score (across scorers)", "Release date", "Organization", "stderr", "Started at", "id", "Logs") and v}


proof = {"import": {"first": {k: v for k, v in first.items()}, "second": {k: v for k, v in second.items()}, "rows_after_first": rows_after_first, "rows_after_second": rows_after_second,
                    "history_rows": history}, "traces": [], "controlled_change": [], "pipeline": {}}


def set_score(external_id, value):
    with psycopg.connect(target, autocommit=True) as w:
        w.execute("UPDATE registry_source_observations SET observation = jsonb_set(observation, '{score}', to_jsonb(%s::float)) WHERE source_id='epoch_ai' AND external_id=%s AND superseded_at IS NULL", (value, external_id))


def trace(scope, query, res, c, number):
    record = next(r for r in merged[c.model_id] if r.scope == scope and "Epoch" in r.source)
    file = [f for f, s in epoch.BENCHMARKS.items() if s["scope"] == scope][0]
    o = next(x for x, w in assessed if w is None and x["observation"]["file"] == file and c.model_id in epoch.offering_ids(x["observation"]["model"], index[x["canonical_key"]]))
    data = o["observation"]
    cell = c.evidence["quality"]
    proof["traces"].append({
        "scope": scope, "query": query, "model_id": c.model_id,
        "1_source_file_row": source_row(data["file"], data["run_id"]) | {"file": data["file"]},
        "2_parsed": {k: data[k] for k in ("benchmark", "model_version", "model", "setting", "score", "score_column", "scale", "stderr", "evaluated_at", "run_by", "log_url", "random_baseline", "score_ceiling", "higher_is_better", "dataset_version")},
        "3_registry_row": {k: o[k] for k in ("source_id", "external_id", "canonical_key", "match_status", "match_basis")},
        "4_evidence_record": {k: getattr(record, k) for k in ("metric", "value", "unit", "tier", "model_id", "date", "scope", "plan", "sample_size", "method", "url")},
        "5_er_pcr_cell": {"utility": cell.utility, "raw_value": cell.raw_value, "tier": cell.tier, "status": cell.status, "used_in_ranking": cell.used_in_ranking},
        "6_score": {"weights": c.score_weights, "score": c.robust_score, "rank": c.rank},
        "7_recommendation": {"selected": res.selection.selected_model_id, "status": res.selection.decision_status}})
    before = {x.model_id: x.robust_score for x in res.candidates}
    for new in (0.10, 0.99):                                      # one eligible value changes in the REGISTRY ROW; everything else is fixed
        set_score(o["external_id"], new / (data["scale"] or 1))
        changed = run(query, {"quality": 10})
        after = {x.model_id: x.robust_score for x in changed.candidates}
        weight = next(x for x in changed.candidates if x.model_id == c.model_id).score_weights["quality"]
        proof["controlled_change"].append({"scope": scope, "model": c.model_id, "registry_value_set_to": new, "published_value": record.value, "weight": weight, "expected_change": weight * (new - record.value),
                                           "actual_change": after[c.model_id] - before[c.model_id], "others_unchanged": all(after[m] == v for m, v in before.items() if m != c.model_id),
                                           "selected_before": res.selection.selected_model_id, "selected_after": changed.selection.selected_model_id})
    set_score(o["external_id"], data["score"])                    # restore the published value
    bridge.reset_cache()


taken = Counter()
for scope, queries in QUERIES.items():
    for query in queries:
        res = run(query, {"quality": 10})
        ranked = [c for c in res.candidates if c.evidence["quality"].used_in_ranking and any(r.scope == scope and "Epoch" in r.source for r in merged.get(c.model_id, []))]
        proof["pipeline"].setdefault(scope, []).append({"query": query, "task_type": res.profile.task_type, "status": res.selection.decision_status, "selected": res.selection.selected_model_id,
                                                         "candidates": [c.model_id for c in res.candidates], "with_epoch_evidence": [c.model_id for c in ranked],
                                                         "without_epoch_selected": run(query, {"quality": 10}, False).selection.selected_model_id})
        want = {"coding": 2, "math": 1, "reasoning": 1}[scope]
        for c in ranked:
            if taken[scope] < want and len(proof["traces"]) < 3 + (scope == "reasoning"):
                trace(scope, query, res, c, len(proof["traces"])); taken[scope] += 1
        if taken[scope] >= want:
            break
    res = None

# ── 4. coverage ──
from categories import category_of
reasons = Counter()
for o, why in assessed:
    reasons["EVIDENCE for ER-PCR" if why is None else ("several results for one model and benchmark" if why.startswith("there are") else why)] += 1
benchmarks = defaultdict(lambda: {"results": 0, "matched_results": 0, "evidence": 0, "run_by": set(), "category": None, "task_type": None, "models": set()})
for o, why in assessed:
    d = o["observation"]; b = benchmarks[d["benchmark"]]
    b["results"] += 1; b["run_by"].add(d["run_by"]); b["category"] = category_of(d["benchmark"]); b["task_type"] = epoch.BENCHMARKS.get(d["file"], {}).get("scope")
    if o["canonical_key"]:
        b["matched_results"] += 1; b["models"].add(o["canonical_key"])
    b["evidence"] += why is None
entries = {e.key: e for e in [type("E", (), {"key": k.canonical_key, "name": k.name, "dev": k.developer_slug}) for k in store.catalog_index()]}
by_model = defaultdict(dict)
for o, why in assessed:
    if o["canonical_key"]:
        d = o["observation"]; cell = by_model[o["canonical_key"]].setdefault(d["benchmark"], [])
        value = d["score"] * d["scale"] if d.get("score") is not None and d.get("scale") else None
        cell.append(("EVIDENCE " if why is None else "") + (f"{value:.3f}" if value is not None else "raw") + (f" ({d['setting']})" if d.get("setting") else ""))
cols = sorted(benchmarks, key=lambda b: (b not in {s["name"] for s in epoch.BENCHMARKS.values()}, -benchmarks[b]["matched_results"], b))
with open(Path(__file__).parent / "results" / "coverage_matrix.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["canonical_key", "model", *cols])
    for key in sorted(by_model, key=lambda k: -len(by_model[k])):
        w.writerow([key, entries[key].name if key in entries else "", *[" | ".join(by_model[key].get(b, [])) for b in cols]])
statuses = Counter(o["match_status"] for o in tables)
active = {e["key"]: e for e in discovery_view.load() if e["kind"] == "catalogue"}
aa = [o for o in observations if o["source_id"] == "artificial_analysis"]
aa_models = {o["canonical_key"] for o in aa if o["canonical_key"] and any(v is not None for v in (o["observation"].get("evaluations") or {}).values())}
epoch_models_matched = {o["canonical_key"] for o in mine if o["canonical_key"]}
from app.services import benchmark_evidence
research = benchmark_evidence.records()
coverage = {
    "model_table": {"records": len(tables), "by_match": dict(statuses), "models_matched_to_catalogue": len({o["canonical_key"] for o in tables if o["canonical_key"]}),
                    "records_matched_to_more_than_one": sum(1 for k, n in Counter(o["canonical_key"] for o in tables if o["canonical_key"]).items() if n > 1)},
    "results": {"rows": len(mine), "identity": dict(Counter(o["match_status"] for o in mine)), "catalogue_models_with_results": len(epoch_models_matched),
                "active_catalogue_models_with_results": len(epoch_models_matched & {k for k, e in active.items() if e["publication"] != "retired"}),
                "unnamed_rows": sum(not o["observation"].get("has_model_version", True) for o in mine), "ambiguous_identity_rows": sum(o["match_status"] == "ambiguous" for o in mine),
                "unmatched_rows": sum(o["match_status"] == "unmatched" for o in mine), "outcome": dict(reasons.most_common())},
    "evidence_records": {"offering_ids": len(records), "records": sum(map(len, records.values())), "by_scope": dict(Counter(r.scope for v in records.values() for r in v)),
                         "routing_candidates_with_evidence": sum(1 for k, e in active.items() if e["routing_candidate"] and any(i["id"] in records for i in e["model_ids"]))},
    "benchmarks": {b: {**{k: (sorted(v) if isinstance(v, set) else v) for k, v in d.items() if k != "models"}, "catalogue_models": len(d["models"])} for b, d in sorted(benchmarks.items(), key=lambda kv: (kv[1]["category"], kv[0]))},
    "by_category": {c: {"benchmarks": sum(d["category"] == c for d in benchmarks.values()), "catalogue_models": len({m for d in benchmarks.values() if d["category"] == c for m in d["models"]}),
                        "evidence": sum(d["evidence"] for d in benchmarks.values() if d["category"] == c)} for c in sorted({d["category"] for d in benchmarks.values()})},
    "against_other_sources": {"artificial_analysis_models_with_an_index": len(aa_models), "epoch_models_with_results": len(epoch_models_matched), "in_both": len(aa_models & epoch_models_matched),
                              "epoch_only": len(epoch_models_matched - aa_models), "aa_provides_individual_benchmark_scores": False,
                              "epoch_rows_relayed_from_artificial_analysis": sum("artificialanalysis" in str(o["observation"].get("source_reference") or "").lower() for o in mine),
                              "research_dataset_records_for_the_same_task_types": sum(len(v) for v in research.values()),
                              "research_records_dropped_when_epoch_covers_the_task": "stored research results for a task type are not used while live registry evidence covers it"}}
proof["coverage"] = coverage
(Path(__file__).parent / "results" / "proof.json").write_text(json.dumps(proof, indent=1, default=str))
print(json.dumps(coverage["results"], indent=1)); print(json.dumps(coverage["model_table"])); print(json.dumps(coverage["evidence_records"])); print(json.dumps(coverage["by_category"], indent=1)); print(json.dumps(coverage["against_other_sources"], indent=1))
for t in proof["traces"]:
    print("\n".join([f"--- {t['scope']} / {t['model_id']}", *[f"  {k}: {v}" for k, v in t.items() if k not in ("scope", "model_id")]]))
for k in proof["controlled_change"]: print(k)
for scope, ps in proof["pipeline"].items():
    for p in ps: print(scope, "| classified as", p["task_type"], "|", p["status"], "| selected", p["selected"], "| without Epoch:", p["without_epoch_selected"], "| Epoch evidence for", p["with_epoch_evidence"])
