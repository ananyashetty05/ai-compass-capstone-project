"""Research-benchmark integration: integrity, identity, scope, leakage, display safety and the frozen router's use of the records.

Tests that need the downloaded datasets (git-ignored) or pandas are skipped when those are absent; everything about what the app loads runs always.
"""
import hashlib
import json
import pickle
from datetime import date
from pathlib import Path

import pytest

from app.core.config import Settings, settings
from app.services import benchmark_evidence as BE
from app.services.model_intel import bridge, discovery_view
from app.services.routing_engine import scoring
from app.services.routing_engine.evidence import T1, T2, records_for
from tests.engine_helpers import mk, prefs, profile

ROOT = Path(__file__).resolve().parents[1]
GENERATED = ROOT / "research" / "benchmarks" / "generated"
SNAPSHOT = json.loads((BE.DATA / "evidence_snapshot.json").read_text())
POOL = json.loads((BE.DATA / "model_benchmarks.json").read_text())
RECON = json.loads((GENERATED / "reconciliation.json").read_text())
CATALOGUE = json.loads((GENERATED / "catalogue_snapshot.json").read_text())
AFTER, BEFORE = date(2026, 12, 1), date(2025, 12, 1)


def raw_data():
    pytest.importorskip("pandas")
    pytest.importorskip("pyarrow")
    from research.benchmarks.manifest import PROCESSED, RAW
    if not (PROCESSED / "observations" / "llmrouterbench.parquet").exists():
        pytest.skip("datasets not downloaded: python -m research.benchmarks.pipeline")
    return RAW


def entries(extra_candidate=False):
    """Discovery-view entries rebuilt from the committed catalogue snapshot (identity fields only)."""
    return [{"key": m["key"], "kind": "catalogue", "name": m["name"], "developer": m["developer"], "publication": m["publication"], "routing_candidate": extra_candidate,
             "executable": False, "sources": [], "prices": [], "benchmarks": [], "match_status": "none", "price_conflict": False, "execution_verified": False,
             "deprecated": False, "availability": "unknown", "updated_at": None,
             "model_ids": [{"provider": p, "id": i} for p, i in m["offerings"]]} for m in CATALOGUE["models"]]


# ── flag and loading ─────────────────────────────────────────────────────────────────────────────────────────────
def test_ranking_evidence_is_on_by_default():
    # On since 2026-12-02 so a deployment shows and uses the dated evidence without extra configuration; the flag still switches it off.
    assert Settings.model_fields["BENCHMARK_EVIDENCE_ENABLED"].default is True


def test_flag_off_leaves_the_curated_store_untouched(monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", False)
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", False)
    curated = {}
    assert bridge.merged_store(curated) is curated


def test_flag_on_adds_records_without_mutating_the_curated_store(monkeypatch):
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", True)
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", False)
    curated = {}
    merged = scoring.default_store()
    assert sum(map(len, merged.values())) == len(SNAPSHOT["records"]) > 0
    bridge.merged_store(curated)
    assert curated == {}


# ── what may be evidence ─────────────────────────────────────────────────────────────────────────────────────────
def test_every_shipped_record_is_valid_quality_evidence():
    for raw in SNAPSHOT["records"]:
        assert BE.problem(raw) is None
        assert raw["metric"] == "quality" and raw["tier"] == T2 and raw["scope"] in ("coding", "math")
        assert raw["sample_size"] >= 30 and raw["date"] and "arXiv" in raw["source"] and raw["url"].startswith("https://")


@pytest.mark.parametrize("change", [{"metric": "cost"}, {"metric": "latency"}, {"metric": "reliability"}, {"metric": "risk"}, {"tier": 4},
                                    {"value": 1.2}, {"value": None}, {"value": float("nan")}, {"value": True}, {"scope": "all"}, {"scope": "reasoning"},
                                    {"sample_size": 29}, {"sample_size": None}, {"model_id": ""}, {"provenance": {"identity": "ambiguous"}},
                                    {"provenance": {"identity": "version_mismatch"}}])
def test_a_record_outside_the_declared_rules_is_rejected(tmp_path, change):
    bad = {**SNAPSHOT["records"][0], **change}
    path = tmp_path / f"{hashlib.sha1(repr(change).encode()).hexdigest()}.json"
    path.write_text(json.dumps({"records": [bad]}))
    assert BE.records(path) == {}


def test_duplicate_evidence_is_dropped_not_chosen_between(tmp_path):
    first = SNAPSHOT["records"][0]
    path = tmp_path / "duplicates.json"
    path.write_text(json.dumps({"records": [first, {**first, "value": 0.99}]}))
    assert BE.records(path) == {}


def test_one_source_per_task_so_scores_are_comparable():
    for scope in {r["scope"] for r in SNAPSHOT["records"]}:
        rows = [r for r in SNAPSHOT["records"] if r["scope"] == scope]
        assert len({(r["source"], r["provenance"]["queries_sha256"], r["sample_size"]) for r in rows}) == 1
        assert len({r["model_id"] for r in rows}) == len(rows)


def test_the_disqualified_source_and_high_empty_results_are_not_evidence():
    assert not [r for r in SNAPSHOT["records"] if r["source"].startswith("xroutebench")]
    for dataset in POOL["datasets"].values():
        for model in dataset["models"]:
            for row in model["rows"]:
                if row["evidence"]:
                    assert (row["empty_rate"] or 0) <= 0.05 + 0.02            # the gate reads the evidence half; the row shows the whole file


def test_source_choice_reads_status_and_counts_only():
    pytest.importorskip("pandas")
    from research.benchmarks.build_evidence import choose
    option = lambda name, routable, matched, queries, eligible=True: {"dataset": "d", "config": "c", "benchmark": name, "routing_candidates": routable,
                                                                      "matched_models": matched, "common_queries": queries, "eligible": eligible}
    assert choose([option("big", 0, 8, 500), option("routable", 1, 2, 40)])["benchmark"] == "routable"
    assert choose([option("b", 0, 8, 500), option("a", 0, 8, 500)])["benchmark"] == "a"
    assert choose([option("bad", 5, 9, 999, eligible=False)]) is None


# ── identity ─────────────────────────────────────────────────────────────────────────────────────────────────────
FAKE = [{"key": "k:one", "publication": "published", "routing_candidate": True, "offerings": [["P", "dev/model-7b-instruct"], ["Q", "dev/Model-X-0905"]]},
        {"key": "k:two", "publication": "published", "routing_candidate": False, "offerings": [["P", "other/shared"]]},
        {"key": "k:three", "publication": "published", "routing_candidate": False, "offerings": [["P", "other/shared"], ["P", "model-4.1"]]}]


@pytest.mark.parametrize("name,official,name_is_id,status,attached", [
    ("m", ("dev/model-7b-instruct", "src", None), False, "exact", "dev/model-7b-instruct"),
    ("m", ("dev/model-x-0905", "src", None), False, "verified_alias", "dev/Model-X-0905"),
    ("m", ("dev/model-7b-instruct-Turbo", "src", None), False, "version_mismatch", None),
    ("m", ("dev/model-x-0324", "src", None), False, "unmatched", None),
    ("m", ("host/model-7b-instruct", "src", None), False, "ambiguous", None),
    ("m", ("other/shared", "src", None), False, "ambiguous", None),
    ("model-4.1", (None, "src", "private endpoint"), False, "ambiguous", None),
    ("model-4.1", None, False, "ambiguous", None),                      # a display name equal to an id is still only a name
    ("model-4.1", None, True, "exact", "model-4.1"),                    # only where the dataset's names ARE api ids
    ("Model (7b)", None, False, "unmatched", None),
])
def test_identity_uses_provider_ids_never_display_names(name, official, name_is_id, status, attached):
    pytest.importorskip("pandas")
    from research.benchmarks.reconcile import match
    found = match(name, official, FAKE, name_is_api_id=name_is_id)
    assert (found["status"], found["offering_id"]) == (status, attached)
    assert found["original_name"] == name


def test_shipped_reconciliation_preserves_identity_and_attaches_only_established_ids():
    offerings = {i for m in CATALOGUE["models"] for _p, i in m["offerings"]}
    for dataset, rows in RECON["datasets"].items():
        for row in rows:
            assert row["original_name"] and row["method"] and row["status"] in ("exact", "verified_alias", "ambiguous", "version_mismatch", "unmatched")
            assert (row["offering_id"] in offerings) if row["status"] in ("exact", "verified_alias") else row["offering_id"] is None
    matched = {r["offering_id"] for rows in RECON["datasets"].values() for r in rows if r["offering_id"]}
    assert {r["model_id"] for r in SNAPSHOT["records"]} <= matched


# ── the frozen router's own rules apply ──────────────────────────────────────────────────────────────────────────
def two_candidates():
    return [mk("openai/gpt-5", q=None, rel=None, inp=1.25, out=10.0), mk("google/gemini-2.5-flash", q=None, rel=None, inp=0.3, out=2.5)]


def quality(rows, model_id):
    return next(r for r in rows if r.model_id == model_id).evidence["quality"]


def test_records_apply_only_to_their_task_and_exact_model_id():
    store = BE.records()
    assert records_for(store, "openai/gpt-5", "coding", "quality") and records_for(store, "openai/gpt-5", "math", "quality")
    for task in ("reasoning", "qa", "research", "creative", None):
        assert not records_for(store, "openai/gpt-5", task, "quality")
    for other in ("gpt-5", "openai/gpt-5:batch", "openai/gpt-5-mini", "openrouter/openai/gpt-5"):
        assert not records_for(store, other, "coding", "quality")


def test_old_runs_are_stale_and_demoted_by_the_existing_rule_but_still_rank():
    p = profile("Write a Python function that sorts a list of records.")
    assert p.task_type == "coding"
    for today, status in ((AFTER, "stale"), (BEFORE, "documented")):
        rows, _ = scoring.score_candidates(two_candidates(), p, prefs(p, weight_overrides={"quality": 10}), evidence_store=BE.records(), today=today)
        cell = quality(rows, "openai/gpt-5")
        cell = cell if isinstance(cell, dict) else cell.model_dump()
        assert cell["status"] == status and cell["utility"] is not None
    from app.services.routing_engine.evidence import effective_tier
    assert effective_tier(T2, "stale") == T1


def test_evidence_reaches_selection_and_a_cost_priority_can_overturn_it():
    p = profile("Write a Python function that sorts a list of records.")

    def pick(weights, store):
        preference = prefs(p, weight_overrides=weights)
        rows, _ = scoring.score_candidates(two_candidates(), p, preference, evidence_store=store, today=AFTER)
        return scoring.select(rows, preference, p)
    assert pick({"quality": 10}, BE.records()).selected_model_id == "openai/gpt-5"
    assert pick({"cost": 10}, BE.records()).selected_model_id == "google/gemini-2.5-flash"
    assert pick({"quality": 10}, {}).decision_status == "insufficient_evidence"


def test_identical_evidence_and_preferences_give_identical_output():
    p = profile("Write a Python function that sorts a list of records.")
    preference = prefs(p, weight_overrides={"quality": 5, "cost": 5})

    def once():
        rows, _ = scoring.score_candidates(two_candidates(), p, preference, evidence_store=BE.records(), today=AFTER)
        selection = scoring.select(rows, preference, p)
        return [(r.model_id, r.rank, r.robust_score, r.score_upper, r.evidence_gaps) for r in rows], selection.selected_model_id, selection.weight_margin
    assert once() == once()


# ── Model Pool ───────────────────────────────────────────────────────────────────────────────────────────────────
def test_results_enrich_existing_models_and_add_no_duplicate_catalogue_model():
    base = entries()
    out = BE.annotate(entries(), today=AFTER)
    assert [e["key"] for e in out if e["kind"] == "catalogue"] == [e["key"] for e in base]
    assert len({e["key"] for e in out}) == len(out)
    assert sum(bool(e["dataset_results"]) for e in out if e["kind"] == "catalogue") > 0


def test_unmatched_dataset_models_are_display_only_discovery_records():
    loose = [e for e in BE.annotate(entries(), today=AFTER) if e["kind"] == "dataset_listing"]
    assert loose
    for e in loose:
        assert not e["executable"] and not e["routing_candidate"] and not e["adapter_supported"] and not e["capabilities"] and not e["prices"]
        assert e["publication"] == "unmatched" and all(r["status"] == "unmatched" for d in e["dataset_results"] for r in d["rows"])


def test_every_figure_has_provenance_and_missing_stays_missing():
    seen_missing = False
    for e in BE.annotate(entries(), today=AFTER):
        for result in e["dataset_results"]:
            assert all(result[k] for k in ("dataset", "paper", "arxiv", "revision", "url", "licence", "retrieved_at", "dataset_model", "identity", "identity_method"))
            for row in result["rows"]:
                assert row["benchmark"] and row["status_label"] and row["status_note"] and row["n"] >= 0
                if result["dataset"] != "xroutebench":
                    assert row["latency_s"] is None                    # not recorded: never zero, never filled in
                    seen_missing = True
    assert seen_missing


@pytest.mark.parametrize("identity,evidence,candidate,run_to,expected", [
    ("exact", True, True, "2026-11-01", "verified"), ("exact", True, True, "2025-10-13", "stale"), ("exact", True, True, None, "partial"),
    ("verified_alias", True, True, "2026-11-01", "partial"), ("exact", True, False, "2025-10-13", "ineligible"),
    ("exact", False, True, "2026-11-01", "display"), ("ambiguous", False, False, None, "unmatched")])
def test_evidence_status(identity, evidence, candidate, run_to, expected):
    row = {"evidence": {"scope": "coding"} if evidence else None, "run_to": run_to, "display_only_reason": "x"}
    assert BE.evidence_status(identity, row, candidate, AFTER)[0] == expected


def test_research_filter_includes_retired_models_and_default_view_is_unchanged():
    out = BE.annotate(entries(), today=AFTER)
    found = discovery_view.query(out, source="research", page_size=100)
    assert found["total"] == found["counts"]["research_models"] and any(e["publication"] == "retired" for e in found["items"])
    assert discovery_view.query(out)["total"] == discovery_view.query(entries())["total"]
    assert discovery_view.query(out, source="unmatched_research")["total"] == found["counts"]["research_unmatched"] > 0


# ── splits and leakage ───────────────────────────────────────────────────────────────────────────────────────────
def test_evidence_question_list_matches_the_digest_in_each_record():
    used = json.loads((GENERATED / "evidence_queries.json").read_text())
    for r in SNAPSHOT["records"]:
        ids = used[r["scope"]]["strict"]
        assert len(ids) == r["sample_size"] and hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest() == r["provenance"]["queries_sha256"]


def test_every_model_outcome_for_a_question_is_in_one_partition_and_no_heldout_question_informed_evidence():
    raw_data()
    from research.benchmarks import splits
    used = json.loads((GENERATED / "evidence_queries.json").read_text())
    for dataset in ("llmrouterbench", "routerbench", "xroutebench"):
        obs = splits.load(dataset)
        if dataset not in splits.OFFICIAL:
            assert obs.groupby("query_hash").partition.nunique().max() == 1
    for scope, source in ((s, SNAPSHOT["selection"][s]["chosen"]) for s in used):
        obs = splits.load(source["dataset"])
        rows = obs[(obs.benchmark == source["benchmark"]) & (obs.config == source["config"])]
        assert set(used[scope]["strict"]) <= set(rows[rows.partition == "evidence"].query_hash)
        assert not set(used[scope]["strict"]) & set(rows[rows.partition == "heldout"].query_hash)


def test_committed_evaluation_reports_no_overlap_and_a_deterministic_router():
    result = json.loads((ROOT / "research" / "results" / "benchmark_integration" / "evaluation.json").read_text())
    for scope in result["scopes"].values():
        assert scope["leakage"]["remaining_overlap_with_evidence"] == {"strict": 0, "loose": 0}
        assert scope["properties"]["deterministic"] and scope["properties"]["hard_constraints"]["satisfied"] == scope["properties"]["hard_constraints"]["checks"]


# ── download integrity, parsing and safety ───────────────────────────────────────────────────────────────────────
def test_a_corrupt_download_is_kept_aside_and_a_valid_copy_is_not_fetched_again(tmp_path, monkeypatch):
    pytest.importorskip("pandas")
    from research.benchmarks import download as D
    good = b"payload"
    meta = {"size": len(good), "sha256": hashlib.sha256(good).hexdigest()}
    monkeypatch.setattr(D, "RAW", tmp_path)
    monkeypatch.setitem(D.DATASETS, "fake", {"repo": "r/x", "revision": "abc", "files": ["a.bin"], "excluded": {}, "data_license": "none"})
    monkeypatch.setattr(D, "listing", lambda repo, rev: {"sha": "abc123", "files": {"a.bin": meta}})
    calls = []
    monkeypatch.setattr(D, "fetch", lambda url, dest, size: (calls.append(url), dest.write_bytes(b"PAYLOAD")))
    with pytest.raises(SystemExit, match="integrity"):
        D.download("fake")
    assert (tmp_path / "fake" / "a.bin.corrupt").exists() and not (tmp_path / "fake" / "a.bin").exists()
    monkeypatch.setattr(D, "fetch", lambda url, dest, size: (calls.append(url), dest.write_bytes(good)))
    first, count = D.download("fake"), len(calls)
    assert D.download("fake")["files"] == first["files"] and len(calls) == count


def test_downloaded_files_still_match_their_recorded_checksums():
    raw = raw_data()
    from research.benchmarks.download import sha256
    for record in raw.glob("*/_download.json"):
        for name, f in json.loads(record.read_text())["files"].items():
            path = record.parent / name
            assert path.stat().st_size == f["size"]
            if f["size"] < 50_000_000:                    # large files are verified by the download step itself
                assert sha256(path) == f["sha256"], name


def test_a_pickle_that_would_run_code_is_refused(tmp_path):
    pytest.importorskip("pandas")
    from research.benchmarks import safe_pickle

    class Runs:
        def __reduce__(self):
            return (eval, ("1+1",))
    path = tmp_path / "bad.pkl"
    path.write_bytes(pickle.dumps(Runs()))
    with pytest.raises(Exception):
        safe_pickle.load(path)


def test_invalid_numbers_become_missing_never_zero():
    pd = pytest.importorskip("pandas")
    from research.benchmarks.extract import _numeric
    values, bad = _numeric(pd.Series(["0.5", "nan", "x", "inf", "1.5", "-1", None]), 0, 1)
    assert values.iloc[0] == 0.5 and values.iloc[1:].isna().all() and bad == 3


def test_split_depends_on_the_question_only():
    pytest.importorskip("pandas")
    from research.benchmarks.common import hash_split, loose_hash, query_hash
    assert query_hash("  What  is 2+2? ") == query_hash("what is 2+2?") != query_hash("what is 2+3?")
    assert loose_hash("What is 2+2 ?") == loose_hash("what is 2+2")
    assert {hash_split(query_hash(f"q{i}")) for i in range(50)} == {"evidence", "heldout"}
    assert hash_split("abc") == hash_split("abc")


def test_historical_cost_conversion_uses_per_million_prices():
    raw = raw_data()
    import pandas as pd
    prices = pd.read_parquet(raw / "xroutebench" / "llm_candidates" / "train.parquet").set_index("model_name")
    from research.benchmarks import splits
    row = splits.load("xroutebench").dropna(subset=["cost_usd"]).iloc[0]
    p = prices.loc[row.model]
    assert row.cost_usd == pytest.approx((row.input_tokens * float(p.input_price_per_1m) + row.output_tokens * float(p.output_price_per_1m)) / 1e6)


def test_no_credentials_in_anything_shipped():
    import re
    secret = re.compile(r"(postgres(ql)?://[^\s\"]+:[^\s\"]+@|\bsk-[A-Za-z0-9_-]{16,}|\bhf_[A-Za-z0-9]{20,}|\baa_[A-Za-z0-9]{20,}|Bearer\s+[A-Za-z0-9._-]{20,})")
    files = [*BE.DATA.glob("*.json"), *GENERATED.glob("*.json"), *(ROOT / "research" / "benchmarks").glob("*.py"), *(ROOT / "research" / "results" / "benchmark_integration").glob("*")]
    for path in files:
        assert not secret.search(path.read_text()), path.name
