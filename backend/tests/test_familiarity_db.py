"""Persistence against a real database. Destructive: runs only against a disposable TEST_DATABASE_URL (see scripts/run_db_tests.py)."""
import json
import os
import uuid

import pytest

DB = os.environ.get("TEST_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not DB, reason="needs TEST_DATABASE_URL (disposable database)")


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from app.core.config import settings
    from app.main import app
    from app.services import user_store
    monkeypatch.setattr(settings, "DATABASE_URL", DB)
    monkeypatch.setattr(settings, "JWT_SECRET", "test-secret-0123456789abcdef0123456789")
    user_store.init_db()
    return TestClient(app)


def register(api, **extra):
    email = f"fam-{uuid.uuid4().hex[:10]}@example.com"
    r = api.post("/api/v1/auth/register", json={"name": "F", "email": email, "password": "password-123!", "user_group": "developer", **extra})
    assert r.status_code == 201, r.text
    return email, r.json()["profile"], {"Authorization": f"Bearer {r.json()['token']}"}


def me(api, h):
    return api.get("/api/v1/auth/me", headers=h).json()


@pytest.mark.parametrize("level", ["beginner", "intermediate", "proficient"])
def test_sign_up_with_a_level_persists_across_sessions(api, level):
    email, profile, h = register(api, familiarity=level)
    assert (profile["familiarity"], profile["familiarity_set"], profile["preferences_customized"]) == (level, True, False)
    again = api.post("/api/v1/auth/login", json={"email": email, "password": "password-123!"}).json()
    assert again["profile"]["familiarity"] == level and me(api, h)["familiarity"] == level


def test_skipping_gives_the_default_marked_not_chosen(api):
    _, profile, _ = register(api)
    assert (profile["familiarity"], profile["familiarity_set"]) == ("intermediate", False)


def test_changing_only_the_level_keeps_weights_and_does_not_mark_them_customised(api):
    _, before, h = register(api)
    after = api.put("/api/v1/profile", json={"familiarity": "proficient"}, headers=h).json()
    assert after["familiarity"] == "proficient" and after["familiarity_set"] and after["routing_preferences"] == before["routing_preferences"]
    assert after["preferences_customized"] is False and me(api, h)["familiarity"] == "proficient"


def test_saving_weights_keeps_the_level_unless_a_new_one_is_sent(api):
    _, before, h = register(api, familiarity="beginner")
    weights = {**before["routing_preferences"], "cost": 0.1}
    after = api.put("/api/v1/profile/preferences", json={"routing_preferences": weights}, headers=h).json()
    assert (after["familiarity"], after["routing_preferences"]["cost"], after["preferences_customized"]) == ("beginner", 0.1, True)
    both = api.put("/api/v1/profile/preferences", json={"routing_preferences": weights, "familiarity": "intermediate"}, headers=h).json()
    assert both["familiarity"] == "intermediate"
    assert api.put("/api/v1/profile", json={"name": "G"}, headers=h).json()["familiarity"] == "intermediate"


def test_invalid_updates_are_rejected_and_change_nothing(api):
    _, _, h = register(api, familiarity="beginner")
    for call in (api.put("/api/v1/profile", json={"familiarity": "expert"}, headers=h),
                 api.put("/api/v1/profile/preferences", json={"routing_preferences": {}, "familiarity": "expert"}, headers=h)):
        assert call.status_code == 422
    assert me(api, h)["familiarity"] == "beginner"


def test_an_existing_account_without_the_key_loads_and_can_choose(api):
    import psycopg
    _, profile, h = register(api)
    legacy = {"quality": 0.9, "cost": 0.5, "latency": 0.85, "reliability": 0.9, "risk": 0.7}              # pre-existing five-dimension row
    with psycopg.connect(DB) as c:
        c.execute("UPDATE users SET routing_preferences=%s WHERE user_id=%s", (json.dumps(legacy), profile["user_id"]))
    old = me(api, h)
    assert (old["familiarity"], old["familiarity_set"], old["routing_preferences"]["quality"]) == ("intermediate", False, 0.9)
    assert api.put("/api/v1/profile", json={"familiarity": "beginner"}, headers=h).json()["familiarity"] == "beginner"
    with psycopg.connect(DB) as c:
        stored = json.loads(c.execute("SELECT routing_preferences FROM users WHERE user_id=%s", (profile["user_id"],)).fetchone()[0])
    assert stored == {**legacy, "familiarity": "beginner"}                                                # nothing else rewritten


def test_the_tutorial_follows_the_saved_level_immediately(api):
    _, _, h = register(api, familiarity="beginner")
    first = api.post("/api/v1/tutorial", json={"model_id": "eco/claude"}, headers=h).json()
    api.put("/api/v1/profile", json={"familiarity": "proficient"}, headers=h)
    second = api.post("/api/v1/tutorial", json={"model_id": "eco/claude"}, headers=h).json()
    assert (first["familiarity"], second["familiarity"]) == ("beginner", "proficient") and len(first["sections"]) > len(second["sections"])


def test_routing_uses_only_a_chosen_level(api):
    _, _, h = register(api)
    q = {"query": "Which model API should I integrate into my app?"}
    assert api.post("/api/v1/route-and-generate", json=q, headers=h).json()["engine"]["familiarity"]["level"] is None
    api.put("/api/v1/profile", json={"familiarity": "beginner"}, headers=h)
    r = api.post("/api/v1/route-and-generate", json=q, headers=h).json()
    assert r["engine"]["familiarity"]["level"] == "beginner" and r["routing_explanation"]["user_context"]["familiarity"] == "beginner"
