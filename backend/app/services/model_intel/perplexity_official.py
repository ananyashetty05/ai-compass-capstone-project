"""Perplexity's OWN published figures, read from its official pages on 2026-12-02. They replace the estimates that other vendors' models used to supply.

Published and used:
  reliability   status.perplexity.com, window "Sep 2026-Dec 2026": App 100% uptime, Website 100%, API 100% (Computer, a different product, 99.86%).
                The lowest of the three lines that serve the search app and its API is used. This is availability reported by the vendor, not a request
                success rate, and the record says so.
  context       the app publishes none; Artificial Analysis documents 200k for Sonar Pro and 127k for Sonar and Sonar Reasoning Pro (see product_facts.json).

Not published anywhere found (Perplexity's pages, Artificial Analysis, search): an IFBench score and a safety score for any Perplexity model. Those two are therefore
shown as not published instead of borrowing another developer's number (see snippet_metrics.NO_PROXY).
"""
from typing import Dict, List

from app.services.routing_engine.evidence import T2, EvidenceRecord

PRODUCT = "eco/perplexity"
STATUS_URL = "https://status.perplexity.com/"
READ_ON = "2026-12-02"
# line -> uptime fraction, as printed on the status page for the window Sep 2026 - Dec 2026
UPTIME = {"App": 1.0, "Website": 1.0, "API": 1.0}


def records() -> Dict[str, List[EvidenceRecord]]:
    low = min(UPTIME.items(), key=lambda kv: (kv[1], kv[0]))
    return {PRODUCT: [EvidenceRecord(
        metric="reliability", value=low[1], unit="0-1 status-page uptime, Sep 2026 to Dec 2026", source="Perplexity status page (published by the vendor)", tier=T2,
        model_id=PRODUCT, date=READ_ON, kind="telemetry", url=STATUS_URL, evidence_class="EXACT",
        method="lowest of the status page's App, Website and API uptime lines for the window shown (" + ", ".join(f"{k} {v:.0%}" for k, v in UPTIME.items()) + ")",
        rationale="Vendor-published availability. It is uptime, not the share of requests that succeed, and it covers only the window the page shows; it is not an independent measurement.")]}
