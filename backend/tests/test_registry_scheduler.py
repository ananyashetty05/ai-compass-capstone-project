"""Scheduled registry refresh: due/backoff rules, independent failures, quota care, time budget, single flight, visibility and the cron endpoint. Hermetic."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.config import settings
from app.services.model_intel import scheduler as Sch
from app.services.model_intel import sync as S
from app.services.model_intel.adapters import providers as P
from app.services.model_intel.store import sync_record
from tests.test_registry_intel import FakeStore, client, env, row

NOW = datetime(2027, 1, 10, 6, 0, tzinfo=timezone.utc)


class Store:
    def __init__(self, locked=False): self.states, self.locked = {}, locked
    def status_counts(self): return {}
    @contextmanager
    def try_lock(self): yield not self.locked
    def source_state(self, sid): return self.states.get(sid)
    def save_sync_state(self, sid, status, data):
        self.states[sid] = sync_record(sid, status, data, self.states.get(sid), NOW.isoformat())


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", True)


def step(name, result=None, calls=None, boom=False, key=None):
    def action():
        calls is not None and calls.append(name)
        if boom:
            raise RuntimeError("postgresql://user:SECRET@host/db")
        return result or {"status": "ok"}
    return (name, action, key)


def run(store, plan, now=NOW, **kw):
    return Sch.run(store, None, now=now, plan=plan, **kw)

from app.services.model_intel.normalize import MATCHER_VERSION

def test_one_failing_step_does_not_stop_the_others_and_leaks_nothing():
    calls, store = [], Store()
    out = run(store, [step("official_docs", boom=True, calls=calls), step("catalog_metadata", calls=calls)])
    assert sorted(calls) == ["catalog_metadata", "official_docs"] and out["status"] == "partial" and "SECRET" not in str(out) + str(store.states)
    assert store.states["registry:official_docs"]["consecutive_failures"] == 1 and store.states["registry:catalog_metadata"]["status"] == "ok"


def test_steps_run_only_when_due_and_failures_back_off():
    calls, store = [], Store()
    run(store, [step("official_docs", calls=calls)])
    assert run(store, [step("official_docs", calls=calls)], now=NOW + timedelta(hours=3))["steps"][0]["status"] == "not_due"
    run(store, [step("official_docs", calls=calls)], now=NOW + timedelta(hours=23))           # a slightly early daily cron still counts
    assert calls == ["official_docs", "official_docs"]
    failing = {"last_attempt_at": NOW.isoformat(), "consecutive_failures": 3, "last_error": "network"}
    assert Sch.wait_seconds(failing, Sch.DAY) == 4 * Sch.RETRY_BASE
    for error in ("rate_limited", "auth", "forbidden"):
        assert Sch.wait_seconds({**failing, "last_error": error}, 3600) == Sch.DAY * Sch.DUE_SLACK


def test_unconfigured_providers_make_no_request_and_count_no_failure(monkeypatch):
    monkeypatch.setattr(settings, "SARVAM_API_KEY", "")
    calls, store = [], Store()
    out = run(store, [step("provider_sarvam", calls=calls, key="SARVAM_API_KEY")])
    assert out["steps"][0]["status"] == "not_configured" and not calls and not store.states and out["status"] == "ok"


def test_time_budget_defers_and_the_deferred_step_goes_first_next_time():
    calls, store, ticks = [], Store(), iter([0, 1, 100, 200])
    store.states["registry:official_docs"] = {"last_attempt_at": (NOW - timedelta(days=3)).isoformat()}
    store.states["registry:catalog_metadata"] = {"last_attempt_at": (NOW - timedelta(days=2)).isoformat()}
    out = run(store, [step("catalog_metadata", calls=calls), step("official_docs", calls=calls)], time_budget_seconds=45, clock=lambda: next(ticks))
    assert calls == ["official_docs"] and out["steps"][1]["status"] == "deferred"


def test_single_flight_and_disabled(monkeypatch):
    calls = []
    assert run(Store(locked=True), [step("official_docs", calls=calls)])["status"] == "skipped"
    monkeypatch.setattr(settings, "REGISTRY_INTELLIGENCE_ENABLED", False)
    assert run(Store(), [step("official_docs", calls=calls)])["status"] == "disabled" and not calls


def test_health_reports_failing_overdue_and_missing_credentials(monkeypatch):
    monkeypatch.setattr(settings, "SARVAM_API_KEY", "")
    rows = [{"source_id": "registry:official_docs", "consecutive_failures": 2, "last_error": "network", "last_attempt_at": NOW.isoformat(), "last_success_at": None},
            {"source_id": "registry:catalog_metadata", "consecutive_failures": 0, "last_attempt_at": NOW.isoformat(), "last_success_at": (NOW - timedelta(days=5)).isoformat()}]
    h = {x["step"]: x for x in Sch.health(rows, NOW)}
    assert h["official_docs"]["state"] == "failing" and h["catalog_metadata"]["state"] == "overdue" and h["provider_sarvam"]["state"] == "not_configured"


def test_an_incomplete_listing_is_not_published(monkeypatch):
    st = FakeStore()
    c = client(lambda r: httpx.Response(200, json={**env([row()]), "pagination": {"has_more": True}}, headers={"X-RateLimit-Remaining": "1"}))
    out = S.sync_artificial_analysis(st, c)
    assert out["status"] == "incomplete" and st.applied == 0 and not st.evidence and st.state["status"] == "error"


def test_a_recent_success_spends_no_requests():
    st = FakeStore()
    st.state = {"status": "ok", "content_hash": f"{MATCHER_VERSION}:abc", "last_success_at": datetime.now(timezone.utc).isoformat()}
    assert S.sync_artificial_analysis(st, client(lambda r: pytest.fail("no request expected")))["requests"] == 0


def test_provider_facts_are_stored_at_the_documented_level_with_capability_languages():
    class PStore:
        def catalog_index(self):
            from app.services.model_intel.normalize import CatalogEntry
            return [CatalogEntry("elevenlabs:x", "elevenlabs", "X", ("eleven_x",))]
        def ensure_vocabulary(self): pass
        def evidence_for(self, **k): return 5
        def upsert_capabilities(self, rows): self.caps = rows
        def upsert_capability_languages(self, rows): self.langs = rows
    body = [{"model_id": "eleven_x", "name": "X", "can_do_text_to_speech": True, "languages": [{"language_id": "hi"}]},
            {"model_id": "not-in-catalogue", "name": "Y", "can_do_text_to_speech": True}]
    st = PStore()
    out = S.sync_provider(st, P.ElevenLabsAdapter(client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))), key="k"))
    assert out["linked_to_catalogue"] == 1 and st.caps == [("elevenlabs:x", "text-to-speech", "elevenlabs_models_api", "supported", "provider_documented", ["text"], ["audio"], 5, None)]
    assert st.langs == [("elevenlabs:x", "text-to-speech", "hi", "output", "elevenlabs_models_api", "provider_documented", 5)]


@pytest.mark.parametrize("secret,header,code", [("", None, 503), ("s3cret", None, 401), ("s3cret", "Bearer wrong", 401)])
def test_cron_endpoint_requires_the_secret(monkeypatch, secret, header, code):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(settings, "CRON_SECRET", secret)
    assert TestClient(app).get("/api/v1/registry/cron", headers={"Authorization": header} if header else {}).status_code == code


def test_vercel_crons_point_at_real_routes():
    import json
    from pathlib import Path
    from app.main import app
    crons = json.loads((Path(__file__).resolve().parents[2] / "vercel.json").read_text())["crons"]
    assert {"/api/v1/catalog/cron", "/api/v1/registry/cron"} == {c["path"] for c in crons} and all(c["path"] in app.openapi()["paths"] for c in crons)
