"""Evidence audit rules (2026-12-02): a product never receives a figure aggregated from other developers' models, and every stored product record is classified."""
from app.services.model_intel import perplexity_official, product_evidence as PE, snippet_metrics as SM

MULTI_DEVELOPER = ["eco/github-copilot", "eco/perplexity", "eco/groq"]
POOL_OR_CATEGORY = ["eco/cursor", "eco/canva", "eco/gamma", "eco/lovable", "eco/figma", "eco/huggingface", "eco/openrouter", "eco/ai21", "eco/sarvam",
                    "eco/midjourney", "eco/flux", "eco/firefly", "eco/runway-gen-3", "eco/kling", "eco/higgsfield", "eco/lyria", "eco/mureka", "eco/cartesia", "eco/gpt-live"]


def _observed():
    A = __import__("app.services.model_intel.apimodels_snapshot", fromlist=["x"])
    rows = [("openai:gpt-6.2-sol", "GPT-6.2 Sol", 99.0), ("anthropic:claude-5-opus", "Claude Opus 5", 98.3), ("zhipu:glm-5.3", "GLM-5.3", 98.6), ("google:gemini-4-neon", "Gemini 4 Neon", 99.1)]
    return [{"source_id": A.SOURCE_ID, "canonical_key": k, "match_status": "matched", "observation": {"name": n, "category": "language", "success_percent": p, "snapshot_date": "2026-12-02"}} for k, n, p in rows]


def test_a_product_that_offers_models_of_several_developers_gets_no_aggregated_figure():
    recs = PE.records(_observed())
    for product in MULTI_DEVELOPER:
        rows = recs.get(product, [])
        # an aggregate of OTHER models' results (APIMODELS or Epoch AI per-model figures); the vendor's own status-page uptime is a single published source
        assert not [r for r in rows if r.evidence_class != "EXACT" and ("median of" in (r.method or "") or "lowest of" in (r.method or "") or "mean" in (r.method or ""))], product
        assert not [r for r in rows if r.source.startswith(("APIMODELS", "MirrorCode", "OTIS", "GPQA", "IFBench", "Artificial Analysis Safety"))], product
    assert not recs.get("eco/github-copilot")


def test_no_pool_or_category_proxy_is_stored():
    recs = PE.records(_observed())
    for product in POOL_OR_CATEGORY:
        assert not [r for r in recs.get(product, []) if "proxy" in r.source.lower() or "pool" in (r.method or "").lower()], product


def test_every_stored_product_record_carries_an_evidence_class():
    recs = {**PE.records(_observed())}
    for rows in [*recs.values(), *SM.product_records().values()]:
        for r in rows:
            assert r.evidence_class in {"EXACT", "VARIANT", "PROXY", "DESCRIPTIVE"}, (r.model_id, r.metric, r.source)
    assert perplexity_official.records()["eco/perplexity"][0].evidence_class == "EXACT"


def test_a_first_party_family_estimate_is_labelled_proxy_and_never_exact():
    recs = PE.records(_observed())
    assert recs["eco/claude"] and all(r.evidence_class == "PROXY" for r in recs["eco/claude"])
    assert all(r.evidence_class == "PROXY" for r in SM.product_records()["eco/grok"])
