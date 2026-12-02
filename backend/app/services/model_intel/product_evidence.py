"""Evidence for the approved PRODUCTS (ChatGPT, Claude, ...) from the measured models behind them, as an ER-PCR ESTIMATE with a named process.

A product is not an API model, and no source measured it. What the router gets is therefore the lowest, most cautious figure of its developer's own current
models, labelled as an estimate (tier T1: "estimate with a named process and rationale"), never as a measurement of the product:

  reliability: the MEDIAN APIMODELS 30-day gateway success rate among the developer's language models in the supplied snapshot (or among the named models of a
               product that is itself one model family, such as ElevenLabs);
  quality:     per task type (coding, math, reasoning), the MEDIAN Epoch AI score among the developer's current catalogue models whose single chosen result is
               evidence on that task's declared benchmark AND was evaluated inside the benchmark freshness window (180 days).

Why the median of fresh results (amendment, 2026-12-02). The earlier rule took the LOWEST score of every current family model and dated the record by the
OLDEST result. That made a product's estimate depend on how many legacy models its developer still lists: Claude's maths estimate came from Claude 3.5 Haiku
(2025, 4.3%) and ChatGPT's from GPT-4o (2025), both stale, so those products got no quality credit at all, while a developer with four recent models kept a
high figure. A product serves its developer's recent models, not every model ever tested; the median of recent results is the same rule for every product
and does not move with the count of models. Products with no fresh result get nothing (UNKNOWN), never an older figure.
ER-PCR's tiers, freshness and rival rules decide what these records can change; none of them is touched here.

EVIDENCE AUDIT RULES (2026-12-02, see research/audit/). Every record here carries an evidence class and none is mixed with another:
  PROXY    a product built on ONE developer's own model family (Claude, ChatGPT, Gemini, DeepSeek, Grok, Claude Code, Codex): an aggregate of that developer's
           recent models, never a measurement of the product itself;
  VARIANT  a product that IS one named set of models (ElevenLabs' Eleven models, Suno's v5/v6, Nano Banana, Gemini Omni Flash).
REJECTED (stored as UNKNOWN, old values kept in research/audit/records_before.json): any figure for a product that offers MODELS OF SEVERAL DEVELOPERS or
whose models nobody can list (GitHub Copilot, Perplexity, Groq, OpenRouter, Hugging Face, Cursor, ...), and every pool or category proxy (a figure borrowed from
unrelated products). A result for Claude, GPT or Gemini is a result for that model, not for the product that lets you select it.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

import re

from app.services.model_intel import apimodels_snapshot, epoch
from app.services.model_intel.epoch import parse_date
from app.services.routing_engine.evidence import T1, EvidenceRecord

DEVELOPER = {"eco/claude": "anthropic", "eco/claude-code": "anthropic", "eco/chatgpt": "openai", "eco/codex": "openai", "eco/gemini": "google",
             "eco/deepseek": "deepseek", "eco/grok": "xai"}
# The model family a product is: a key counts only when its model name starts so (Gemma and GPT-OSS are not the Gemini or ChatGPT product) and is a chat model.
FAMILY = {"eco/claude": r"claude", "eco/claude-code": r"claude", "eco/chatgpt": r"gpt-\d", "eco/codex": r"gpt-\d", "eco/gemini": r"gemini-", "eco/deepseek": r"deepseek-[4-9]", "eco/grok": r"grok-"}
NOT_CHAT = re.compile(r"embedding|tts|transcribe|live|omni|image|vision|audio|translate|robotics|pro-|-pro$|agent|code|build", re.I)
# A product that officially lists the models it offers: those exact catalogue models, and no others. Perplexity's help centre (read 2026-12-02, "What advanced AI
# models are included in my subscription") lists these for Pro and Max; Kimi K3 is left out because two catalogue models share that name.
EXPLICIT = {"eco/perplexity": ["openai:gpt-6.2-sol", "google:gemini-4-neon", "anthropic:claude-sonnet-5-5", "anthropic:claude-5.5-sonnet", "zhipu:glm-5.3", "xai:grok-4.7",
                               "nvidia:nemotron-3.5-super-vl"],
            # GitHub Copilot's own "Supported AI models in Copilot" table (read 2026-12-02), every model listed as GA that has one unambiguous catalogue record.
            "eco/github-copilot": ["openai:gpt-6.2-sol", "openai:gpt-6.2-astra", "openai:gpt-6.1-sol", "openai:gpt-6.1-terra", "openai:gpt-6-astra", "openai:gpt-6-luna", "openai:gpt-6-sol",
                                   "openai:gpt-5.6-luna", "openai:gpt-5.6-sol", "openai:gpt-5.4-nano", "anthropic:claude-opus-5-5", "anthropic:claude-5.5-opus", "anthropic:claude-sonnet-5-5",
                                   "anthropic:claude-5.5-sonnet", "anthropic:claude-5-sonnet", "anthropic:claude-5.5-haiku", "anthropic:claude-fable-5.2", "anthropic:claude-4.5-haiku",
                                   "anthropic:claude-4.6-sonnet", "anthropic:claude-4.8-opus", "google:gemini-3.8-flash", "google:gemini-4-neon", "google:gemini-4-carbon",
                                   "google:gemini-4-argon", "google:gemini-4-hydrogen", "xai:grok-4.5", "xai:grok-4.6", "xai:grok-4.7"],
            # Groq's production models (console.groq.com/docs/models, read 2026-12-02) that have a catalogue record.
            "eco/groq": ["openai:gpt-oss-120b", "openai:gpt-oss-20b", "meta:llama-3.3-70b", "meta:llama-3.1-8b"]}
NAMES = {"eco/elevenlabs": ["Eleven v4", "Eleven v4 Turbo", "Eleven v3", "Eleven Multilingual v2", "Eleven Flash v2.5"],
         "eco/nano-banana": ["Nano Banana 2.1", "Nanobanana2", "Nanobanana2-gemini", "Nanobananapro-gemini", "Gemini 3 Pro Image", "gemini-3.1-flash-image"],
         "eco/suno": ["Suno Music (v5 & v6)"], "eco/gemini-omni": ["Omni Flash (Gemini)"]}


def in_family(product: str, key: Optional[str]) -> bool:
    if product in EXPLICIT:
        return key in EXPLICIT[product]
    if not key or not key.startswith(DEVELOPER[product] + ":"):
        return False
    tail = key.split(":", 1)[1]
    return bool(re.match(FAMILY[product], tail)) and not NOT_CHAT.search(tail)


LIMIT = ("An estimate, not a measurement of the product: no source measured this product, so the median figure of the recently measured models behind it is used. "
         "The product may behave differently.")


def _reliability(observed: Iterable[Dict[str, Any]]) -> Dict[str, List[EvidenceRecord]]:
    rows = [r["observation"] | {"canonical_key": r.get("canonical_key"), "also_keys": r["observation"].get("also_keys")} for r in observed if r["source_id"] == apimodels_snapshot.SOURCE_ID]
    out: Dict[str, List[EvidenceRecord]] = {}
    for product in sorted({*DEVELOPER, *NAMES}):                  # EXPLICIT (multi-developer) products are rejected: see the module docstring
        if product in DEVELOPER:
            found = [o for o in rows if (in_family(product, o["canonical_key"]) or any(in_family(product, k) for k in o.get("also_keys") or [])) and o["category"] == "language"]
        else:
            found = [o for o in rows if o["name"] in NAMES[product]]
        if not found:
            continue
        low = _median_row(found, lambda o: (o["success_percent"], o["name"]))
        out[product] = [EvidenceRecord(
            metric="reliability", value=round(_median([o["success_percent"] for o in found]) / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated for the product",
            tier=T1, model_id=product, date=min(o["snapshot_date"] for o in found), kind="telemetry", url=apimodels_snapshot.URL,
            evidence_class="PROXY" if product in DEVELOPER else "VARIANT",
            method=(f"median of {len(found)} models' published APIMODELS 30-day gateway success rates (middle model {low['name']} {low['success_percent']:g}%); snapshot "
                    f"{low['snapshot_date']}; reporting period unknown; sample size unknown"),
            rationale=f"{LIMIT} {apimodels_snapshot.LIMITS}")]
    return out


def _median(values: List[float]) -> float:
    import statistics
    return float(statistics.median(values))


def _median_row(rows: List[Any], key) -> Any:
    """The row at the (lower) median position, so the method can name a real model."""
    ordered = sorted(rows, key=key)
    return ordered[(len(ordered) - 1) // 2]


def _fresh(day: str, today) -> bool:
    from datetime import date as _date
    from app.services.routing_engine.policy import POLICY
    today = today or _date.today()
    return (today - parse_date(day)).days <= POLICY.freshness_for("benchmark")


def _quality(observed: List[Dict[str, Any]], current: Optional[Set[str]], today=None) -> Dict[str, List[EvidenceRecord]]:
    chosen: Dict[tuple, List[tuple]] = {}
    for r, why in epoch.assess(observed):
        if why is not None or (current is not None and r["canonical_key"] not in current):
            continue
        o = r["observation"]
        if not _fresh(parse_date(o["evaluated_at"]).isoformat(), today):
            continue                         # a result older than the benchmark window does not describe what the product serves today
        spec = epoch.BENCHMARKS[o["file"]]
        chosen.setdefault((r["canonical_key"], spec["scope"]), []).append((o["score"] * o["scale"], r["canonical_key"], parse_date(o["evaluated_at"]).isoformat(), spec))
    out: Dict[str, List[EvidenceRecord]] = {}
    for product in [*DEVELOPER]:                                    # EXPLICIT (multi-developer) products are rejected: see the module docstring
        for scope in sorted({s for _, s in chosen}):
            found = [x for (key, s), rows in chosen.items() if s == scope and in_family(product, key) for x in rows]
            if not found:
                continue
            low = _median_row(found, lambda x: (x[0], x[1]))
            spec = low[3]
            out.setdefault(product, []).append(EvidenceRecord(
                metric="quality", value=round(_median([x[0] for x in found]), 6), unit="0-1 benchmark success rate", source=f"{spec['name']} ({epoch.ATTRIBUTION}), estimated for the product", tier=T1,
                model_id=product, date=min(x[2] for x in found), scope=scope, kind="benchmark", url=spec["page"], sample_size=None, evidence_class="PROXY",
                method=f"median of {len(found)} current models' Epoch AI scores on {spec['name']} evaluated in the last 180 days (middle model {low[1]} {low[0]:.3f}); one chosen result per model",
                rationale=f"{LIMIT} {spec['covers']}."))
    return out


# Products with no published model list (or none the catalogue can identify): they take the POOL estimate, labelled as such. Media products take the APIMODELS
# category figure (image, video or audio).
TEXT_POOL = ["eco/cursor", "eco/canva", "eco/gamma", "eco/lovable", "eco/figma", "eco/huggingface", "eco/openrouter", "eco/ai21", "eco/sarvam", "eco/groq"]
MEDIA = {"eco/midjourney": "image", "eco/flux": "image", "eco/firefly": "image", "eco/runway-gen-3": "video", "eco/kling": "video", "eco/higgsfield": "video",
         "eco/lyria": "audio", "eco/mureka": "audio", "eco/cartesia": "audio", "eco/gpt-live": "audio"}


def _pool(observed: List[Dict[str, Any]], current_keys: Optional[Set[str]], have: Dict[str, List[EvidenceRecord]], today=None) -> Dict[str, List[EvidenceRecord]]:
    from app.services.model_intel import family_proxy, snippet_metrics as SM
    import statistics
    out: Dict[str, List[EvidenceRecord]] = {}
    scoped: Dict[str, List[tuple]] = {}
    for r, why in epoch.assess(observed):
        if why is None and r["canonical_key"] and (current_keys is None or r["canonical_key"] in current_keys) and family_proxy._chat(r["canonical_key"]):
            o = r["observation"]
            if not _fresh(parse_date(o["evaluated_at"]).isoformat(), today):
                continue                     # same freshness rule as the product estimates
            spec = epoch.BENCHMARKS[o["file"]]
            scoped.setdefault(spec["scope"], []).append((o["score"] * o["scale"], parse_date(o["evaluated_at"]).isoformat(), spec))
    rel = [(r["observation"]["success_percent"], r["observation"]["snapshot_date"]) for r in observed
           if r["source_id"] == apimodels_snapshot.SOURCE_ID and r["match_status"] == "matched" and r["observation"]["category"] == "language"]
    cats: Dict[str, List[tuple]] = {}
    for r in observed:
        if r["source_id"] == apimodels_snapshot.SOURCE_ID:
            cats.setdefault(r["observation"]["category"], []).append((r["observation"]["success_percent"], r["observation"]["snapshot_date"]))
    devs = SM.by_developer()
    pool_if, pool_safety = statistics.median(v["if"] for v in devs.values()), statistics.median(v["safety"] for v in devs.values())
    for product in TEXT_POOL:
        mine = have.get(product, [])
        basis = "no model list is published for this product, so the pool of measured chat models is used"
        for scope, found in scoped.items():
            if len(found) >= 3 and not any(r.metric == "quality" and r.scope == scope for r in mine):
                v = statistics.median(x[0] for x in found)
                out.setdefault(product, []).append(EvidenceRecord(
                    metric="quality", value=round(v, 6), unit="0-1 benchmark success rate", source=f"{found[0][2]['name']} ({epoch.ATTRIBUTION}), estimated by pool proxy", tier=T1, model_id=product,
                    date=min(x[1] for x in found), scope=scope, kind="benchmark", url=found[0][2]["page"],
                    method=f"median of {len(found)} current chat models' Epoch AI scores on {found[0][2]['name']} evaluated in the last 180 days; {basis}", rationale=f"{LIMIT} {basis}."))
        if len(rel) >= 3 and not any(r.metric == "reliability" for r in mine):
            out.setdefault(product, []).append(EvidenceRecord(
                metric="reliability", value=round(min(x[0] for x in rel) / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated by pool proxy",
                tier=T1, model_id=product, date=min(x[1] for x in rel), kind="telemetry", url=apimodels_snapshot.URL,
                method=f"lowest of {len(rel)} measured chat models' APIMODELS 30-day gateway success rates; {basis}", rationale=f"{LIMIT} {basis}."))
        if not any(r.metric == "risk" for r in mine):
            out.setdefault(product, []).append(SM._proxy_safety(product, pool_safety, basis + f" (median Safety Index {pool_safety:g})"))
        if not any(r.metric == "quality" and r.source.startswith("IFBench") for r in mine):
            out.setdefault(product, []).extend(SM._proxy_if(product, pool_if, basis + f" (median IFBench {pool_if:g})"))
    for product, cat in MEDIA.items():
        rows = cats.get(cat, [])
        if len(rows) >= 2 and not any(r.metric == "reliability" for r in have.get(product, [])):
            out.setdefault(product, []).append(EvidenceRecord(
                metric="reliability", value=round(min(x[0] for x in rows) / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated by category proxy",
                tier=T1, model_id=product, date=min(x[1] for x in rows), kind="telemetry", url=apimodels_snapshot.URL,
                method=f"lowest of {len(rows)} {cat} models' published APIMODELS 30-day gateway success rates; reporting period unknown; sample size unknown",
                rationale=f"An estimate by category proxy, not a measurement of the product. {apimodels_snapshot.LIMITS}"))
    return out


def records(observed: List[Dict[str, Any]], current_keys: Optional[Set[str]] = None, today=None) -> Dict[str, List[EvidenceRecord]]:
    from app.services.model_intel import perplexity_official, snippet_metrics
    out: Dict[str, List[EvidenceRecord]] = {}
    for found in (_reliability(observed), _quality(observed, current_keys, today), snippet_metrics.product_records(), perplexity_official.records()):
        for product, rows in found.items():
            out.setdefault(product, []).extend(rows)
    # No pool or category proxy is stored: a figure borrowed from unrelated products is not evidence about this product (audit rule, see the docstring).
    return out
