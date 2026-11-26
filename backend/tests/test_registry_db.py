"""Database integration for the registry SQL. Destructive: runs only against a disposable TEST_DATABASE_URL (see scripts/run_db_tests.py)."""
import glob
import os
from pathlib import Path

import pytest

DB = os.environ.get("TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not DB, reason="needs TEST_DATABASE_URL (disposable database)")
MIGRATIONS = sorted(glob.glob(str(Path(__file__).resolve().parents[1] / "migrations" / "*.sql")))


@pytest.fixture
def store():
    import psycopg
    from app.services.model_intel.store import RegistryStore
    for f in [*MIGRATIONS, *MIGRATIONS]:                                    # applying everything twice must be harmless
        with psycopg.connect(DB, prepare_threshold=None) as c:
            c.execute(Path(f).read_text())
    with psycopg.connect(DB, prepare_threshold=None) as c:
        c.execute("TRUNCATE registry_eval_runs, registry_capability_languages, registry_model_capabilities, registry_benchmarks, registry_evidence RESTART IDENTITY CASCADE")
        c.execute("DELETE FROM catalog_sources WHERE source_id LIKE 'registry:%'")
        c.execute("INSERT INTO catalog_developers (slug, data) VALUES ('openai','{\"slug\":\"openai\",\"name\":\"OpenAI\"}') ON CONFLICT DO NOTHING")
        c.execute("INSERT INTO catalog_lineages (lineage_key, developer_slug, data) VALUES ('t|db','openai','{\"lineage_key\":\"t|db\",\"developer\":\"openai\",\"family\":\"t\",\"track\":\"t\"}') ON CONFLICT DO NOTHING")
        c.execute("""INSERT INTO catalog_models (canonical_key, developer_slug, lineage_key, verification, retention, lifecycle, publication, availability, data)
                     VALUES ('t:db','openai','t|db','officially_confirmed','unmanaged','active','published','public',
                     '{"canonical_key":"t:db","developer":"openai","name":"DB test","family":"t","track":"t","lineage_key":"t|db"}') ON CONFLICT DO NOTHING""")
    return RegistryStore(DB)


def test_capabilities_pivot_and_languages_are_idempotent_and_retractable(store):
    store.ensure_vocabulary()
    ev = store.evidence_for(source_id="d", source_kind="official_doc", url="https://x", content_hash="h")
    assert store.evidence_for(source_id="d", source_kind="official_doc", url="https://x", content_hash="h") == ev
    row = ("t:db", "translation", "d", "supported", "provider_documented", ["text"], ["text"], ev, "en")
    assert store.upsert_capabilities([row]) == 1 and store.upsert_capabilities([row]) == 0
    lang = ("t:db", "translation", "hi", "input", "d", "provider_documented", ev)
    assert store.upsert_capability_languages([lang]) == 1 and store.upsert_capability_languages([lang]) == 0
    assert store.capability_rows()[0]["pivot_language"] == "en" and store.language_rows()[0]["language_tag"] == "hi"
    assert store.retract_unasserted({("t:db", "d"): set()}) == 1 and store.capability_rows()[0]["status"] == "unknown"


def test_eval_runs_keep_history_and_only_completed_runs_publish_values(store):
    import psycopg
    from app.services.task_eval import runner, store as eval_store
    pending = runner.evaluate("reasoning", "t:db", "m", None, "no key")
    assert eval_store.record(store, pending) is True
    assert eval_store.record(store, runner.evaluate("reasoning", "t:db", "m", None, "no key")) is False   # unchanged pending state is not repeated
    done = runner.evaluate("reasoning", "t:db", "m", runner.Executor("test-double", "m", lambda c, i: f"ANSWER: {c['answer']}"))
    assert eval_store.record(store, done) is True
    assert sorted(r["status"] for r in store.eval_runs("t:db")) == ["completed", "pending"]
    values = [b for b in store.current_benchmarks() if b["metric_key"] == "aic_reasoning_accuracy"]
    assert len(values) == 1 and values[0]["value"] == 1.0 and values[0]["task_scopes"] == []
    with pytest.raises(psycopg.errors.CheckViolation):                       # the schema itself forbids a value on an unfinished run
        store.save_eval_run({**done, "run_id": "bad", "status": "failed"})


def test_scheduler_state_lock_and_catalogue_loading(store):
    from app.services.catalog.store import PgStore
    store.save_sync_state("registry:official_docs", "ok", {"models": 3})
    store.save_sync_state("registry:official_docs", "error", {"last_error": "network"})
    state = store.source_state("registry:official_docs")
    assert state["consecutive_failures"] == 1 and state["last_count"] == 3 and state["status"] == "failed"
    assert "registry:official_docs" in PgStore(DB).load().sources             # registry rows never break catalogue loading
    with store.try_lock() as first:
        assert first is True
