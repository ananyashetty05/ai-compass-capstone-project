"""What Artificial Analysis's own documentation establishes about each benchmark, and therefore how ER-PCR may treat it.

Read on 2026-12-01 from the pages below. "None" means the pages read do NOT state it; it is not filled in from example values or convention.
ER-PCR's bridge ranks a benchmark only when its stored definition has a verified numeric scale AND the task scopes it is valid for
(``bridge.to_records``). Artificial Analysis states neither for any of these, so all are shown and none ranks. This table documents that decision; it does
not itself switch anything on. To rank one, the research team would need a documented scale and a justified mapping to query task types, recorded in
``registry_metric_definitions`` with their source.
"""
from __future__ import annotations

from typing import Any, Dict

CHECKED_ON = "2026-12-01"
INTELLIGENCE_URL = "https://artificialanalysis.ai/methodology/intelligence-benchmarking"
CAPABILITY_URL = "https://artificialanalysis.ai/methodology/capability-indexes"
DOCS_URL = "https://artificialanalysis.ai/data-api/docs"
NOT_PUBLISHED = "Artificial Analysis states it no longer publishes this index; the API field is always null."
NOT_RANKED = "Shown, not used to rank: no numeric scale and no mapping to query task types is stated."


def _entry(name: str, covers: str, version: Any, url: str, treatment: str = NOT_RANKED, published: bool = True) -> Dict[str, Any]:
    return {"name": name, "covers": covers, "version": version, "scale_min": None, "scale_max": None, "higher_is_better": None, "task_scopes": [],
            "published": published, "treatment": treatment, "url": url, "checked_on": CHECKED_ON}


def _domain(name: str, field_name: str) -> Dict[str, Any]:
    return _entry(name, f"A capability index for {field_name} work, weighted from component benchmarks. AA notes it may not apply to every use case.",
                  None, CAPABILITY_URL)


DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "artificial_analysis_intelligence_index": _entry(
        "Intelligence Index", "A weighted synthesis of knowledge work, coding, science and general evaluations (25% each); primarily text-based and English-language. "
        "AA notes it may not apply directly to every use case.", "5.0.2", INTELLIGENCE_URL),
    "artificial_analysis_coding_index": _entry("Coding Index", "Not defined on the methodology pages read.", None, DOCS_URL, NOT_PUBLISHED, False),
    "artificial_analysis_agentic_index": _entry("Agentic Index", "Not defined on the methodology pages read.", None, DOCS_URL, NOT_PUBLISHED, False),
    "artificial_analysis_economics_index": _domain("Economics Index", "economics"),
    "artificial_analysis_engineering_index": _domain("Engineering Index", "engineering"),
    "artificial_analysis_finance_and_accounting_index": _domain("Finance and Accounting Index", "finance and accounting"),
    "artificial_analysis_healthcare_and_medical_index": _domain("Healthcare and Medical Index", "healthcare and medical"),
    "artificial_analysis_legal_index": _domain("Legal Index", "legal"),
    "artificial_analysis_strategy_and_ops_index": _domain("Strategy and Operations Index", "strategy and operations"),
}


def describe(metric_key: str) -> Dict[str, Any]:
    return DEFINITIONS.get(metric_key) or _entry(metric_key.replace("artificial_analysis_", "").replace("_", " ").title(), "Not documented on the pages read.", None, DOCS_URL)
