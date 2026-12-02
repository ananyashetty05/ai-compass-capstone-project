"""Perplexity shows only figures that Perplexity or a named source published for it; nothing is borrowed from other developers' models."""
from app.services import model_metrics as M, model_registry
from app.services.model_intel import perplexity_official as PO, product_evidence as PE, snippet_metrics as SM
from app.services.routing_engine import evidence as EV


def test_reliability_is_the_vendors_own_status_page_figure_and_outranks_any_estimate():
    rec = PO.records()["eco/perplexity"][0]
    assert (rec.metric, rec.tier, rec.url) == ("reliability", EV.T2, "https://status.perplexity.com/") and rec.value == 1.0
    assert "not the share of requests that succeed" in rec.rationale
    got = PE.records([])["eco/perplexity"]
    assert any(r.metric == "reliability" and r.tier == EV.T2 for r in got)


def test_no_instruction_following_or_safety_figure_is_borrowed_for_perplexity():
    assert SM.estimate_for("eco/perplexity") == {} and SM.display("eco/perplexity") == {}
    got = PE.records([])["eco/perplexity"]
    assert not any(r.metric == "risk" or (r.metric == "quality" and r.source.startswith("IFBench")) for r in got)


def test_the_card_reads_context_from_the_named_source_and_says_instruction_following_and_safety_are_not_published():
    m = next(x for x in model_registry.approved_models() if x.model_id == "eco/perplexity")
    card = M.for_product(m)
    cell = card["metrics"] if "metrics" in card else card
    assert cell["context_window"]["status"] == "documented" and "200k" in cell["context_window"]["display"] and cell["context_window"]["use"] == "display_only"
    assert cell["instruction_following"]["status"] == "unavailable" and cell["safety"]["status"] == "unavailable"
