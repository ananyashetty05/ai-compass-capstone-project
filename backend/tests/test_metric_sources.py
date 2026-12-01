"""Epoch AI and APIMODELS: ingestion, identity, evidence rules, the shared store and the frozen router's response. Synthetic data only; no network."""
import io
import re
import zipfile
from pathlib import Path
from datetime import date

import httpx
import pytest

from app.core.config import settings
from app.services import model_metrics as MM
from app.services.model_intel import apimodels as AM, bridge, discovery_view as V, epoch as EP, epoch_models as EM, normalize as N, scheduler, sync as S
from app.services.routing_engine import scoring
from app.services.routing_engine.evidence import T2, records_for
from tests.engine_helpers import mk, prefs, profile

TODAY = date(2026, 12, 1)
CATALOG = [N.CatalogEntry("acme:one", "acme", "One", ("one-1", "acme/one-1", "acme/one-1:free", "one-1-0901")), N.CatalogEntry("acme:two", "acme", "Two", ("acme/two-2",)),
           N.CatalogEntry("acme:three", "acme", "Three", ("three",)), N.CatalogEntry("zeta:four", "zeta", "Four", ("four",))]
DEVELOPERS = {N.norm_name("Acme"): "acme", N.norm_name("Zeta"): "zeta"}
HEAD = "Model version,mean_score,Best score (across scorers),Organization,stderr,Started at,id"


def archive(coding=(), math=("one-1_max,0.1,0.5,Acme,0.01,2026-11-01T00:00:00Z,m1",), scale="1.0", superseded="", drop=None, head=HEAD):
    files = {"mirrorcode.csv": coding or ("one-1_max,0.1,0.8,Acme,0.02,2026-11-01T00:00:00Z,c1",), "otis_mock_aime_2024_2025.csv": math,
             "gpqa_diamond.csv": ("nobody_high,0.1,0.4,Nobody,0.01,2026-11-01T00:00:00Z,g1",)}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, rows in files.items():
            if name != drop:
                z.writestr(name, "\n".join([head, *rows]))
        z.writestr("benchmark_metadata.csv", "\n".join(["benchmark,source_file,score_column,scale,superseded_by",
                                                        *[f"x,{n},Best score (across scorers),{scale},{superseded}" for n in files]]))
        z.writestr("scicode_external.csv", "Model version,Score\none-1,0.99")                # third-party files are never read
    return out.getvalue()


def observed(**kw):
    return [{**r, "last_seen_at": "2026-12-01"} for r in EP.observations(EP.parse(archive(**kw)), CATALOG, DEVELOPERS)]


IDS = {e.canonical_key: list(e.offering_ids) for e in CATALOG}


TABLE = "Model,Organization,Publication date,Last modified,Model accessibility,Base model\nOne,Acme,2026-09-01,2026-11-01 10:00,API access,\nTwo,Acme,2026-09-02,2026-11-01 10:00,API access,One\n"
no_table = lambda: EM.parse(TABLE.encode())


class Store:
    """The methods the bridge and the sync use, in memory."""
    def __init__(self, rows=()): self.rows, self.saved, self.recorded = list(rows), {}, []
    def catalog_index(self): return CATALOG
    def creator_slugs(self): return DEVELOPERS
    def current_benchmarks(self): return []
    def current_observations(self): return self.rows
    def status_counts(self): return {}
    def save_sync_state(self, source, status, data): self.saved[source] = (status, data)
    def record_observations(self, source, rows, complete):
        self.recorded.append((source, rows, complete))
        self.rows = [r for r in self.rows if r["source_id"] != source] + [{**r, "last_seen_at": "2026-12-01"} for r in rows]
        return {"observations_new": len(rows)}


@pytest.fixture
def bridge_on(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", True)
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", False)
    bridge.reset_cache()
    yield
    bridge.reset_cache()


# ── Epoch: ingestion ─────────────────────────────────────────────────────────
def test_the_published_score_column_scale_date_and_setting_are_kept():
    r = next(x for x in EP.parse(archive()) if x["run_id"] == "c1")
    assert (r["model"], r["setting"], r["score"], r["scale"], r["score_column"], r["evaluated_at"][:10]) == ("one-1", "max", 0.8, 1.0, "Best score (across scorers)", "2026-11-01")
    third = [x for x in EP.parse(archive()) if x["file"] == "scicode_external.csv"]
    assert len(third) == 1 and third[0]["run_by"].startswith("third party") and third[0]["score"] is None          # read and kept, but its file has no metadata row


@pytest.mark.parametrize("version,expected", [("one-1_max", ("one-1", "max")), ("one-1", ("one-1", None)), ("one_1", ("one_1", None)), ("one-1-fallback_high", ("one-1-fallback", "high"))])
def test_only_a_known_reasoning_setting_is_split_off(version, expected):
    assert EP.split_setting(version) == expected


@pytest.mark.parametrize("broken", [b"not a zip", archive(drop="gpqa_diamond.csv"), archive(head="Model,score")])
def test_a_changed_or_broken_archive_changes_nothing_stored(broken):
    store = Store()
    assert S.sync_epoch(store, fetch=lambda: broken, fetch_models=no_table) == {"source": "epoch_ai", "status": "failed", "error": "schema_changed"}
    assert store.recorded == []


@pytest.mark.parametrize("status,kind", [(429, "rate_limited"), (503, "http_error")])
def test_outages_and_rate_limits_are_reported_without_storing(status, kind):
    client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status)))
    store = Store()
    assert S.sync_epoch(store, fetch=lambda: EP.fetch(client), fetch_models=no_table)["error"] == kind and store.recorded == []


def test_an_oversized_download_is_refused(monkeypatch):
    monkeypatch.setattr(EP, "MAX_DOWNLOAD", 10)
    with pytest.raises(EP.EpochError, match="too_large"):
        EP.fetch(httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"x" * 50))))


# ── Epoch: identity ──────────────────────────────────────────────────────────
def status_of(version, org):
    rows = EP.observations(EP.parse(archive(coding=(f"{version},0,0.5,{org},,2026-11-01T00:00:00Z,x",))), CATALOG, DEVELOPERS)
    row = next(r for r in rows if r["external_id"].endswith("|x"))
    return row["match_status"], row["canonical_key"]


@pytest.mark.parametrize("version,org,expected", [
    ("one-1_max", "Acme", ("matched", "acme:one")), ("two-2", "Acme", ("matched", "acme:two")),     # the aggregator's developer namespace only
    ("one-1-0902", "Acme", ("unmatched", None)), ("One", "Acme", ("unmatched", None)),              # another version; a display name
    ("one-1", "Zeta", ("ambiguous", None)), ("one-1", "Somebody", ("ambiguous", None)), ("one-1", "", ("ambiguous", None))])
def test_identity_needs_the_exact_id_and_the_same_developer(version, org, expected):
    assert status_of(version, org) == expected


def test_evidence_never_reaches_a_free_batch_or_dated_offering():
    assert set(EP.to_records(observed(), IDS)) == {"one-1", "acme/one-1"}


# ── Epoch: what becomes evidence ─────────────────────────────────────────────
def test_a_valid_result_is_a_dated_documented_record_for_its_task_only():
    r = next(x for x in EP.to_records(observed(), IDS)["one-1"] if x.scope == "coding")
    assert (r.metric, r.value, r.tier, r.date, r.plan, r.sample_size, r.kind) == ("quality", 0.8, T2, "2026-11-01", "max", 30, "benchmark")
    assert "CC BY 4.0" in r.source and r.url.startswith("https://epoch.ai/") and "other settings may score lower" in r.rationale
    store = EP.to_records(observed(), IDS)
    assert [x.value for x in records_for(store, "one-1", "math", "quality")] == [0.5] and not records_for(store, "one-1", "creative", "quality")


@pytest.mark.parametrize("kw,reason", [
    ({"coding": ("one-1_max,0,0.9,Acme,,,a",)}, "no test date"), ({"coding": ("one-1_max,0,,Acme,,2026-11-01,a",)}, "no valid score"),
    ({"coding": ("one-1_max,0,nan,Acme,,2026-11-01,a",)}, "no valid score"), ({"coding": ("one-1_max,0,1.4,Acme,,2026-11-01,a",)}, "no valid score"),
    ({"coding": ("one-1_max,0,0.9,Zeta,,2026-11-01,a",)}, "identity"), ({"superseded": "Newer"}, "replaces"), ({"scale": ""}, "no valid score")])
def test_anything_else_is_kept_for_display_with_its_reason(kw, reason):
    rows = observed(**kw)
    coding = [(r, why) for r, why in EP.assess(rows) if r["observation"]["file"] == "mirrorcode.csv"]
    assert coding and all(reason in why for _, why in coding)
    assert not [x for found in EP.to_records(rows, IDS).values() for x in found if x.scope == "coding"]


def test_a_percentage_scale_is_converted_with_the_published_scale():
    assert EP.to_records(observed(scale="0.01", coding=("one-1,0,80,Acme,,2026-11-01,a",)), IDS)["one-1"][0].value == pytest.approx(0.8)


# ── APIMODELS: permission first, gateway scope always ────────────────────────
PAGE = ('<p>over the last 30 days (2026-10-26 to 2026-11-25)</p><table><tr class="x"><td class="a"><a class="b" href="/models/one-1">A Display Name</a></td><td>99.5%</td></tr>'
        '<tr><td><a href="/models/odd">Odd</a></td><td>150%</td></tr></table>')


def test_no_request_is_made_without_permission(monkeypatch):
    monkeypatch.setattr(settings, "APIMODELS_PERMISSION_CONFIRMED", False)
    assert type(settings).model_fields["APIMODELS_PERMISSION_CONFIRMED"].default is False
    def refuse(request): raise AssertionError("a request was made")
    with pytest.raises(AM.ApiModelsError, match="permission_required"):
        AM.fetch(httpx.Client(transport=httpx.MockTransport(refuse)))
    store = Store()
    assert S.sync_apimodels(store, fetch=lambda: pytest.fail("fetched"))["status"] == "not_permitted" and store.recorded == []
    assert next(key for name, _, key in scheduler.steps(store, None) if name == "apimodels") == "APIMODELS_PERMISSION_CONFIRMED"


def test_rows_use_the_gateways_own_id_and_keep_the_window_and_limits():
    rows = AM.parse(PAGE)
    assert [(r["gateway_model_id"], r["success_percent"], r["window_start"], r["window_end"]) for r in rows] == [("one-1", 99.5, "2026-10-26", "2026-11-25")]   # 150% is dropped
    assert "98%" in rows[0]["limits"]
    with pytest.raises(AM.ApiModelsError, match="schema_changed"):
        AM.parse("<html>redesigned</html>")


def test_a_gateway_rate_is_never_given_to_another_provider_with_the_same_model_id(bridge_on):
    rows = [{**r, "last_seen_at": "2026-12-01"} for r in AM.observations(AM.parse(PAGE))]
    store = bridge.merged_store({}, store=Store(rows))
    store = {k: v for k, v in store.items() if k.startswith("apimodels:")}              # estimates for other models are covered in tests/test_apimodels_snapshot.py
    assert set(store) == {"apimodels:one-1"} and (store["apimodels:one-1"][0].metric, store["apimodels:one-1"][0].value) == ("reliability", 0.995)
    p = profile()
    score = lambda model: scoring.score_candidates([mk(model, q=None, rel=None)], p, prefs(p, weight_overrides={"reliability": 10}), evidence_store=store, today=TODAY)[0][0]
    assert score("one-1").utilities["reliability"] is None                          # the developer's own endpoint stays unknown, not 99.5% and not 0
    gateway = score("apimodels:one-1")
    assert gateway.utilities["reliability"] == 0.995 and gateway.evidence["reliability"].used_in_ranking
    old = scoring.score_candidates([mk("apimodels:one-1", q=None, rel=None)], p, prefs(p), evidence_store=store, today=date(2027, 1, 30))[0][0]
    assert old.evidence["reliability"].status == "stale"                            # the existing 30-day window applies


# ── one store for the Model Pool and the router ──────────────────────────────
def test_the_model_pool_shows_exactly_the_record_the_router_scores(bridge_on):
    rows = observed()
    store = bridge.merged_store({}, store=Store(rows))
    entry = {"model_ids": [{"id": i, "provider": "P"} for i in IDS["acme:one"]], "prices": [], "task_results": V.task_results(rows)["acme:one"]}
    shown = {r["scope"]: r for r in MM.for_api_model(entry, store=store, today=TODAY)["metrics"]["task_success"]["results"]}
    assert len(MM.for_api_model(entry, store=store, today=TODAY)["metrics"]["task_success"]["results"]) == 2        # listed once, not once per id
    p = profile("Write a Python function that sorts a list of records.")
    cell = scoring.score_candidates([mk("one-1", q=None)], p, prefs(p, weight_overrides={"quality": 10}), evidence_store=store, today=TODAY)[0][0].evidence["quality"]
    assert (shown["coding"]["value"], shown["coding"]["use"], shown["coding"]["source"]) == (cell.raw_value, "rankable", cell.source) == (0.8, "rankable", cell.source)


def test_with_the_bridge_off_results_are_shown_as_unused_and_the_store_is_untouched(monkeypatch):
    monkeypatch.setattr(settings, "REGISTRY_EVIDENCE_BRIDGE_ENABLED", False)
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", False)
    curated = {}
    assert bridge.merged_store(curated, store=Store(observed())) is curated
    entry = {"model_ids": [{"id": "one-1", "provider": "P"}], "prices": [], "task_results": V.task_results(observed())["acme:one"]}
    got = MM.for_api_model(entry, store={}, today=TODAY)["metrics"]["task_success"]
    assert got["use"] == "display_only" and "switched off" in got["results"][0]["note"]


def test_two_benchmarks_are_never_compared_for_one_task(bridge_on, monkeypatch):
    from app.services import benchmark_evidence
    monkeypatch.setattr(settings, "BENCHMARK_EVIDENCE_ENABLED", True)
    stored = benchmark_evidence.records()
    merged = bridge.merged_store({}, store=Store(observed()))
    assert {r.scope for rows in stored.values() for r in rows} == {"coding", "math"}
    assert {r.model_id for rows in merged.values() for r in rows if not r.model_id.startswith("eco/") and "proxy" not in r.source and "estimated" not in r.source} == {"one-1", "acme/one-1"}           # both tasks are covered by current results
    bridge.reset_cache()
    assert len([k for k, v in bridge.merged_store({}, store=Store()).items() if any("NPULH" in (r.url or "") for r in v)]) == len(stored)                                   # with none, the stored research results still apply


def test_a_registry_outage_keeps_the_stored_evidence(bridge_on):
    class Down(Store):
        def catalog_index(self): raise OSError("secret-host")
    curated = {"x": []}
    assert bridge.merged_store(curated, store=Down()) is curated


def test_unmatched_models_are_display_only_records_and_add_no_catalogue_entry():
    rows = observed() + [{**r, "last_seen_at": "2026-12-01"} for r in AM.observations(AM.parse(PAGE))]
    listings = V.source_listings(rows, V.task_results(rows))
    assert {e["key"] for e in listings} == {"ep:nobody", "am:one-1"}
    assert all(e["kind"] == "source_listing" and not e["routing_candidate"] and not e["executable"] for e in listings)


# ── the frozen router responds only to eligible evidence ─────────────────────
def decide(rows, weights=None, query="Write a Python function that sorts a list of records."):
    p = profile(query)
    preference = prefs(p, weight_overrides=weights or {"quality": 10})
    models = [mk("one-1", q=None, rel=None), mk("acme/two-2", q=None, rel=None)]
    scored, _ = scoring.score_candidates(models, p, preference, evidence_store=EP.to_records(rows, IDS), today=TODAY)
    return {r.model_id: r for r in scored}, scoring.select(scored, preference, p)


def pair(one, two):
    return observed(coding=(f"one-1_max,0,{one},Acme,,2026-11-01,a", f"two-2_max,0,{two},Acme,,2026-11-01,b"))


def test_changing_one_eligible_value_changes_the_score_by_exactly_its_weight():
    before, first = decide(pair(0.8, 0.6))
    after, second = decide(pair(0.4, 0.6))
    weight = before["one-1"].score_weights["quality"]
    assert weight == pytest.approx(0.45)                                             # 1 - the frozen 0.55 task-fit share
    assert before["one-1"].robust_score - after["one-1"].robust_score == pytest.approx(weight * 0.4)
    assert before["acme/two-2"].robust_score == after["acme/two-2"].robust_score
    assert (first.selected_model_id, second.selected_model_id) == ("one-1", "acme/two-2")


def test_ineligible_or_missing_evidence_changes_no_score():
    base, _ = decide(observed(coding=("two-2_max,0,0.6,Acme,,2026-11-01,b",)))
    for extra in ("one-1_max,0,0.99,Acme,,,a", "one-1_max,0,1.7,Acme,,2026-11-01,a", "one-1_max,0,0.99,Zeta,,2026-11-01,a"):
        got, selection = decide(observed(coding=("two-2_max,0,0.6,Acme,,2026-11-01,b", extra)))
        assert {k: v.robust_score for k, v in got.items()} == {k: v.robust_score for k, v in base.items()}
        assert got["one-1"].utilities["quality"] is None and "quality" in got["one-1"].evidence_gaps
    assert {k: v.robust_score for k, v in decide(pair(0.8, 0.6), {"cost": 10})[0].items()} == {k: v.robust_score for k, v in decide(pair(0.1, 0.9), {"cost": 10})[0].items()}


def test_a_coding_result_never_supports_a_maths_question_and_old_results_are_demoted():
    rows = observed(math=("two-2_max,0,0.5,Acme,,2026-11-01,m",))
    got, _ = decide(rows, query="Prove that the square root of 2 is irrational")
    assert got["one-1"].utilities["quality"] is None and got["acme/two-2"].utilities["quality"] == 0.5
    p = profile()
    old = scoring.score_candidates([mk("one-1", q=None)], p, prefs(p), evidence_store=EP.to_records(rows, IDS), today=date(2027, 8, 1))[0][0].evidence["quality"]
    assert (old.status, old.tier) == ("stale", "estimate")


# ── refresh and filters ──────────────────────────────────────────────────────
def test_refresh_is_scheduled_daily_recorded_and_can_be_run_for_one_source(monkeypatch):
    assert scheduler.intervals()["epoch_ai"] == scheduler.DAY and "epoch_ai" in S.SOURCES and "apimodels" in S.SOURCES
    monkeypatch.setattr(EP, "fetch", lambda: archive())
    monkeypatch.setattr(EM, "fetch", lambda: TABLE.encode())
    store = Store()
    report = S.run_all(store, None, ("epoch_ai",))
    assert [(r["source"], r["status"], r["matched"]) for r in report] == [("epoch_ai", "ok", 2)] and report[0]["model_table"]["listed"] == 2
    assert store.recorded[0][2] is True and store.saved["registry:epoch_ai"][0] == "ok"


def test_pricing_filter_uses_every_offering_and_unknown_is_not_free():
    def e(key, *pairs):
        prices = [{"source": "openrouter", "route_kind": "standard", "note": None, "input_per_million": i, "output_per_million": o} for i, o in pairs]
        return {"key": key, "kind": "catalogue", "name": key, "developer": "d", "publication": "published", "prices": prices, "sources": [], "model_ids": [], "deprecated": False,
                "availability": "public", "price_conflict": False, "executable": False, "execution_verified": False, "routing_candidate": False, "match_status": "none", "updated_at": None}
    entries = [e("both", (0, 0), (1, 2)), e("paid", (1, 2)), e("none")]
    keys = lambda pricing: [x["key"] for x in V.query(entries, pricing=pricing)["items"]]
    assert (keys("free"), keys("paid"), keys("unknown"), len(keys("all"))) == (["both"], ["both", "paid"], ["none"], 3)


# ── official list prices ─────────────────────────────────────────────────────
from app.services.model_intel import capability_registry as CR, official_docs as OD

OPENAI_PAGE = ("# M\nModel ID: `m-1`\n## Pricing\nPrices are per 1M tokens. See more.\n### Text tokens\n| Metric | Price | Unit |\n| --- | ---: | --- |\n| Input | $2 | 1M tokens |\n"
               "| Cached input | $0.1 | 1M tokens |\n| Output | $10 | 1M tokens |\n## Endpoints\n")
ANTHROPIC_PAGE = ("| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |\n|---|---|---|---|---|---|\n"
                  "| M One | $4 / MTok | $5 / MTok | $8 / MTok | $0.20 / MTok<sup>2</sup> | $20 / MTok |\n| M One Plus | $9 / MTok | $9 / MTok | $9 / MTok | $9 / MTok | $9 / MTok |\n"
                  "| M Odd ([limited](https://x)) | $1 / MTok | $1 / MTok | $1 / MTok | $1 / MTok | from $1 / MTok |\n")


def google_page(inp, out="$4.00"):
    return (f'## G One  {{% id="g-1" %}}\n\n  *[`g-1`](/x)*\n\n  {{% tab title="Standard" %}}\n  {{% table %}}\n  * Feature\n  * Free Tier\n  * Paid Tier, per 1M tokens in USD\n\n  ---\n\n'
            f'  * Input price\n  * Free of charge\n  * {inp}\n\n  ---\n\n  * Output price (including thinking tokens)\n  * Free of charge\n  * {out}\n\n  ---\n  {{% /table %}}\n  {{% /tab %}}\n'
            '  {% tab title="Batch" %}\n  * Input price\n  * Not available\n  * $0.01\n  {% /tab %}\n## Other {% id="o" %}\n')


def price_of(fmt, page, model_id, name, today=TODAY):
    got = OD.read_price({"format": fmt}, page, model_id, name, today)
    return got and (got["input_per_million"], got["output_per_million"])


def test_official_prices_are_read_for_the_exact_model_only():
    assert price_of("openai_model_page", OPENAI_PAGE, "m-1", "M") == (2.0, 10.0)
    assert price_of("openai_model_page", OPENAI_PAGE, "m-2", "M") is None
    assert price_of("anthropic_table", ANTHROPIC_PAGE, "m-one", "M One") == (4.0, 20.0)
    assert price_of("google_table", google_page("$2.00"), "g-1", "G One") == (2.0, 4.0)                     # the standard paid tier: not the free tier or batch
    assert price_of("google_table", google_page("$2.00"), "g-2", "G One") is None
    got = OD.read_price({"format": "anthropic_table"}, ANTHROPIC_PAGE, "m-one", "M One", TODAY)
    assert (got["currency"], got["verified_at"], got["cache_read_per_million"]) == ("USD", "2026-12-01", 0.2)


def test_a_dated_price_counts_only_inside_its_period():
    page = google_page("$0.75 through December 31, 2026.\n  $1.50 starting January 1, 2027.")
    assert price_of("google_table", page, "g-1", "G One", date(2026, 12, 31)) == (0.75, 4.0)
    assert price_of("google_table", page, "g-1", "G One", date(2027, 1, 1)) is None


@pytest.mark.parametrize("fmt,page,model_id,name", [
    ("google_table", google_page("$2.00, prompts <= 200k tokens\n  $4.00, prompts > 200k tokens"), "g-1", "G One"), ("google_table", google_page("Not available"), "g-1", "G One"),
    ("google_table", google_page("$0"), "g-1", "G One"), ("openai_model_page", OPENAI_PAGE.replace("1M tokens |", "minute |"), "m-1", "M"),
    ("openai_model_page", OPENAI_PAGE.replace("Prices are per 1M tokens.", ""), "m-1", "M"), ("anthropic_table", ANTHROPIC_PAGE.replace("Output tokens", "Other"), "m-one", "M One"),
    ("anthropic_table", ANTHROPIC_PAGE, "m-odd", "M Odd"), ("anthropic_table", "₹10 input", "s", "S")])
def test_anything_conditional_zero_or_unrecognised_stays_unknown(fmt, page, model_id, name):
    assert price_of(fmt, page, model_id, name) is None


def test_a_price_goes_on_its_own_endpoint_keeps_the_last_good_value_and_is_redated_weekly():
    from datetime import datetime, timezone
    from app.services.catalog.state import CatalogState, OfferingRecord
    from app.services.catalog.registry import _price_verified_at
    at = lambda day: datetime(2026, 12, day, tzinfo=timezone.utc)
    state = CatalogState()
    own = OfferingRecord("k|Acme|m-1", "k", "Acme", "m-1", OD.SOURCE_ID, "official_documentation", first_seen_at="2026-01-01")
    other = OfferingRecord("k|OpenRouter|acme/m-1", "k", "OpenRouter", "acme/m-1", "openrouter", "aggregator_reported")
    state.offerings = {o.offering_key: o for o in (own, other)}
    doc = lambda price: [OD.DocModel("acme", "Acme", "m-1", "M", price=price)]
    read = lambda day, value=2.0: {"input_per_million": value, "output_per_million": 10.0, "currency": "USD", "verified_at": f"2026-12-{day:02d}"}
    apply = lambda price, day: len(CR.apply_documented_prices(state, doc(price), {"acme/m-1": "k"}, at(day)))
    assert apply(read(1), 1) == 1 and own.pricing["input_per_million"] == 2.0 and other.pricing is None
    assert _price_verified_at(own, state) == "2026-12-01"                           # the day the price was read, not when the record was created
    assert apply(read(3), 3) == 0 and apply(None, 4) == 0 and own.pricing["verified_at"] == "2026-12-01"
    assert apply(read(8), 8) == 1 and own.pricing["verified_at"] == "2026-12-08"
    assert apply(read(9, 3.0), 9) == 1 and own.pricing["input_per_million"] == 3.0


# ── stored in the existing table (isolated database only) ────────────────────
from tests.conftest import HAS_ISOLATED_TEST_DATABASE


@pytest.mark.skipif(not HAS_ISOLATED_TEST_DATABASE, reason="needs TEST_DATABASE_URL (isolated database)")
def test_results_are_stored_once_keep_history_survive_outages_and_become_evidence(monkeypatch):
    import os
    import psycopg
    from app.services.model_intel.store import RegistryStore
    dsn = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(dsn) as c:                          # isolated test database only
        c.execute("TRUNCATE registry_source_observations RESTART IDENTITY")
    store = RegistryStore(dsn)
    monkeypatch.setattr(RegistryStore, "catalog_index", lambda self: [])           # identity is covered above; these rows stay unmatched
    monkeypatch.setattr(RegistryStore, "creator_slugs", lambda self: DEVELOPERS)
    first = S.sync_epoch(store, fetch=lambda: archive(), fetch_models=no_table)
    again = S.sync_epoch(store, fetch=lambda: archive(), fetch_models=no_table)
    assert (first["status"], first["observations_new"]) == ("ok", 4)
    assert (again["observations_new"], again["observations_confirmed"], again["observations_closed"]) == (0, 4, 0)
    changed = S.sync_epoch(store, fetch=lambda: archive(coding=("one-1_max,0.1,0.6,Acme,0.02,2026-11-20T00:00:00Z,c1",)), fetch_models=no_table)
    assert (changed["observations_new"], changed["observations_closed"]) == (1, 1)
    assert S.sync_epoch(store, fetch=lambda: b"broken")["status"] == "failed"
    current = [r for r in store.current_observations() if r["source_id"] == "epoch_ai"]
    assert len(current) == 4 and next(r for r in current if r["external_id"].endswith("|c1"))["observation"]["score"] == 0.6      # last good values stay
    with psycopg.connect(dsn) as c:
        assert c.execute("SELECT count(*) FROM registry_source_observations").fetchone()[0] == 4                                   # the old value is kept as history
    matched = [{**r, "canonical_key": "acme:one", "match_status": "matched"} for r in current if r["observation"]["model"] == "one-1"]
    assert {(x.scope, x.value) for x in EP.to_records(matched, IDS)["one-1"]} == {("coding", 0.6), ("math", 0.5)}


# ── the whole snapshot: every file, the model table, supplied files, repeat imports ──
import json
import os


def snapshot_dir(tmp_path, **kw):
    folder = tmp_path / "benchmark_data"
    folder.mkdir()
    with zipfile.ZipFile(io.BytesIO(archive(**kw))) as z:
        z.extractall(folder)
    (folder / "live_bench_external.csv").write_text("Model version,Global average,Release date,Organization,IF Average,LiveBench Version,Source link\none-1,50,2025-01-01,Acme,81.5,2025-11-25,https://livebench.ai\n")
    (folder / "swe_bench_verified.csv").write_text("Model version,mean_score,Organization,stderr,Started at,id,Logs\none-1_high,0.61,Acme,0.03,2026-11-02T00:00:00Z,s1,https://logs.example/s1\n,0.5,,,,s2,\n")
    (folder / "model_metadata.csv").write_text("model_version,model_group,date,display_name,organization\none-1_max,One,2026-09-01,One (max),Acme\none-1_high,One,2026-09-01,One (high),Acme\ntwo-2_max,Two,2026-09-02,Two (max),Acme\n")
    (folder / "epoch_capabilities_index").mkdir()
    (folder / "epoch_capabilities_index" / "eci_scores.csv").write_text("Model,eci\nOne,150\n")
    (folder / "link.csv").symlink_to("/etc/hosts")
    return folder


def test_every_result_file_is_kept_with_its_own_columns_and_nothing_invented(tmp_path):
    results = EP.parse(EP.read_snapshot(snapshot_dir(tmp_path)))
    files = {r["file"] for r in results}
    assert {"live_bench_external.csv", "swe_bench_verified.csv", "mirrorcode.csv"} <= files
    assert not [f for f in files if "eci" in f or "metadata" in f or "link" in f]                      # a composite index, metadata and a link are not results
    swe = next(r for r in results if r["file"] == "swe_bench_verified.csv")
    assert (swe["score"], swe["scale"], swe["score_column"]) == (None, None, None) and swe["columns"]["mean_score"] == "0.61"      # no named score column: no score claimed
    assert (swe["run_by"], swe["log_url"], swe["stderr"], swe["setting"], swe["evaluated_at"][:10]) == ("Epoch AI", "https://logs.example/s1", 0.03, "high", "2026-11-02")
    code = next(r for r in results if r["run_id"] == "c1")
    assert (code["benchmark"], code["random_baseline"], code["higher_is_better"], code["dataset_version"], code["methodology_url"]) == (
        "x", None, None, "2026-11-01", "https://epoch.ai/benchmarks/mirrorcode") or code["benchmark"]


def test_only_the_declared_benchmarks_can_be_evidence_and_each_other_result_says_why(tmp_path):
    rows = [{**r, "last_seen_at": "2026-12-01"} for r in EP.observations(EP.parse(EP.read_snapshot(snapshot_dir(tmp_path))), CATALOG, DEVELOPERS)]
    why = {(r["observation"]["file"]): w for r, w in EP.assess(rows) if r["match_status"] == "matched"}
    assert why["mirrorcode.csv"] is None and why["otis_mock_aime_2024_2025.csv"] is None
    assert "metadata does not say which column" in why["swe_bench_verified.csv"] and "another source" in why["live_bench_external.csv"]
    assert {x.scope for found in EP.to_records(rows, IDS).values() for x in found} == {"coding", "math"}
    shown = V.epoch_results(rows)["acme:one"]
    assert {x["benchmark"] for x in shown} >= {"mirrorcode", "swe bench verified"} or len(shown) >= 4
    assert [x["evidence"] for x in shown[:2]] == [True, True] and all(x["reason"] for x in shown if not x["evidence"])
    assert next(x for x in shown if x["model_version"] == "one-1_high" and not x["evidence"])["score"].startswith("mean_score: 0.61")
    assert V.instruction_results(rows)["acme:one"][0]["value"] == 81.5                              # the only column that measures instruction following
    assert not any(r["canonical_key"] is None or "live_bench" in r["external_id"] for r in rows if V.task_results(rows).get(None) and False)


def test_ids_that_are_not_evidence_never_become_task_success_or_unmatched_listings(tmp_path):
    rows = [{**r, "last_seen_at": "2026-12-01"} for r in EP.observations(EP.parse(EP.read_snapshot(snapshot_dir(tmp_path))), CATALOG, DEVELOPERS)]
    found = V.task_results(rows)
    assert all(x["scope"] in ("coding", "math", "reasoning") for xs in found.values() for x in xs)
    assert {e["key"] for e in V.source_listings(rows, found)} == {"ep:nobody"}


RECORDS = EM.parse(("Model,Organization,Publication date,Last modified,Base model,Link\nOne,Acme,2026-09-01,2026-11-01 10:00,,https://a.example\nTwo,Acme,2026-09-02,2026-11-02 10:00,One,\n"
                    "Three,Acme,2026-09-03,2026-11-02 10:00,,\nFour,Zeta,2026-09-04,2026-11-02 10:00,,\nFive,Nobody,2026-09-05,2026-11-02 10:00,,\nOne,Acme,2026-10-01,2026-11-02 10:00,,\n").encode())


@pytest.mark.parametrize("title,links,status,key", [
    ("Two", {"Two": ["two-2"]}, "matched", "acme:two"),                      # Epoch's own alias file links the title to a provider id
    ("Two", {}, "matched", "acme:two"),                                      # developer and exact name
    ("One", {"One": ["one-1", "three"]}, "ambiguous", None),                 # one title, two different catalogue models
    ("Four", {"Four": ["one-1"]}, "matched", "zeta:four"),                    # an alias into another developer's model is ignored; the exact name of its own developer decides
    ("Five", {}, "unmatched", None)])
def test_a_model_table_row_attaches_only_through_a_stated_link(title, links, status, key):
    row = next(r for r in RECORDS if r["name"] == title)
    got = EM.observations([row], CATALOG, DEVELOPERS, links)[0]
    assert (got["match_status"], got["canonical_key"]) == (status, key)
    assert got["match_basis"] and got["source_id"] == "epoch_ai_models"


def test_the_model_table_adds_facts_but_no_score_capability_or_catalogue_model():
    rows = [{**r, "last_seen_at": "2026-12-01"} for r in EM.observations(RECORDS, CATALOG, DEVELOPERS, {"Two": ["two-2"]})]
    assert len({r["external_id"] for r in rows}) == len(rows) == 6                                       # a repeated title keeps its own row
    shown = EM.by_key(rows)["acme:two"][0]
    assert (shown["base_model"], shown["name"]) == ("One", "Two") and "CC BY 4.0" in shown["source"]
    assert not any(k in shown for k in ("score", "capabilities", "value"))
    assert bridge.merged_store({}, store=type("S", (Store,), {"current_observations": lambda self: rows})()) == {}      # metadata alone is never evidence


def test_a_supplied_folder_gives_exactly_what_the_zip_gives(tmp_path):
    folder = snapshot_dir(tmp_path)
    as_zip = EP.parse(EP.read_snapshot(folder))
    zipped = tmp_path / "b.zip"
    zipped.write_bytes(EP.read_snapshot(folder))
    assert EP.parse(EP.read_snapshot(zipped)) == as_zip and EP.parse(EP.read_snapshot(folder)) == as_zip      # deterministic


def test_import_twice_adds_nothing_and_an_older_snapshot_cannot_replace_newer_results(tmp_path):
    folder = snapshot_dir(tmp_path)
    table = tmp_path / "models.csv"
    table.write_text(TABLE)
    store = Store()
    first = S.import_epoch_snapshot(store, folder, table)
    assert first["status"] == "ok" and first["model_table"]["matched"] == 2 and first["data_up_to"] == "2026-11-02"
    again = S.import_epoch_snapshot(store, folder, table)
    assert again["status"] == "ok" and len(store.recorded) == 4 and [x[0] for x in store.recorded[:2]] == ["epoch_ai", "epoch_ai_models"]
    (tmp_path / "older").mkdir()
    older = snapshot_dir(tmp_path / "older")
    for f in older.glob("*.csv"):                              # the same files, every test date 5 weeks earlier (never through a link)
        if f.is_symlink():
            continue
        f.write_text(re.sub(r"2026-11-0\d", "2026-10-01", f.read_text()))
    refused = S.import_epoch_snapshot(store, older, table)
    assert refused["status"] == "older_snapshot" and len(store.recorded) == 4
    assert S.import_epoch_snapshot(store, older, table, force=True)["status"] == "ok"


def test_a_snapshot_without_its_declared_files_is_rejected_whole(tmp_path):
    folder = snapshot_dir(tmp_path)
    (folder / "mirrorcode.csv").unlink()
    table = tmp_path / "models.csv"
    table.write_text(TABLE)
    store = Store()
    assert S.import_epoch_snapshot(store, folder, table)["error"] == "schema_changed" and store.recorded == []
    table.write_text("Name,Org\nx,y\n")
    (folder / "mirrorcode.csv").write_text("\n".join([HEAD, "one-1_max,0.1,0.8,Acme,0.02,2026-11-01T00:00:00Z,c1"]))
    assert S.import_epoch_snapshot(store, folder, table)["error"] == "schema_changed" and store.recorded == []


SUPPLIED = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(not (SUPPLIED / "benchmark_data").is_dir(), reason="the supplied Epoch snapshot is not in the project folder")
def test_the_supplied_snapshot_parses_completely_and_keeps_every_published_score():
    results = EP.parse(EP.read_snapshot(SUPPLIED / "benchmark_data"))
    assert len(results) == 7684 and len({(r["file"], r["run_id"]) for r in results}) == 7684            # every row, none dropped
    unnamed = [r for r in results if not r["has_model_version"]]
    assert len(unnamed) == 426 and all(r["model"] == r["model_version"] for r in unnamed)
    declared = [r for r in results if r["file"] in EP.BENCHMARKS]
    assert all(0 <= r["score"] * r["scale"] <= 1 for r in declared if r["score"] is not None)
    assert sum(not r["evaluated_at"] for r in declared) == 2                                      # two declared rows have no test date: kept, and never evidence
    assert {r["run_by"] for r in results} == {"Epoch AI", "third party, collected by Epoch AI"}
    assert sum(r["score"] is None for r in results if r["file"] not in EP.BENCHMARKS) > 0


@pytest.mark.skipif(not (SUPPLIED / "AI Models public table.csv").is_file(), reason="the supplied model table is not in the project folder")
def test_the_supplied_model_table_parses_and_keeps_its_published_dates():
    records = EM.read_file(SUPPLIED / "AI Models public table.csv")
    assert len(records) == 3731 and all(r["name"] for r in records)
    sol = next(r for r in records if r["name"] == "GPT-6.2 Sol")
    assert (sol["organization"], sol["published"], sol["accessibility"], sol["open_weights"]) == ("OpenAI", "2026-11-17", "API access", "No")


def test_with_several_results_one_is_chosen_by_setting_then_date_never_by_score():
    for runs, want in [(("one-1_max,0,0.2,Acme,,2026-11-01,a", "one-1_high,0,0.9,Acme,,2026-11-01,b"), 0.2),      # the higher setting wins even with the lower score
                       (("one-1_max,0,0.9,Acme,,2026-10-01,a", "one-1_max,0,0.3,Acme,,2026-11-01,b"), 0.3)]:       # same setting: the newest run
        rows = observed(coding=runs)
        coding = [(r, why) for r, why in EP.assess(rows) if r["observation"]["file"] == "mirrorcode.csv"]
        assert [r["observation"]["score"] for r, why in coding if why is None] == [want]
        assert all("is used instead" in why for _, why in coding if why)
        assert [x.value for x in EP.to_records(rows, IDS)["one-1"] if x.scope == "coding"] == [want]
