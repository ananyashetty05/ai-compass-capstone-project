"""Evidence for the approved PRODUCTS (ChatGPT, Claude, ...) from the measured models behind them, as an ER-PCR ESTIMATE with a named process.

A product is not an API model, and no source measured it. What the router gets is therefore the lowest, most cautious figure of its developer's own current
models, labelled as an estimate (tier T1: "estimate with a named process and rationale"), never as a measurement of the product:

  reliability: the LOWEST APIMODELS 30-day gateway success rate among the developer's language models in the supplied snapshot (or among the named models of a
               product that is itself one model family, such as ElevenLabs);
  quality:     per task type (coding, math, reasoning), the LOWEST Epoch AI score among the developer's current catalogue models whose single chosen result
               is evidence on that task's declared benchmark.

The date of a record is the OLDEST contributing date, so it goes stale as soon as any part of it would. Products with no such models get nothing.
ER-PCR's tiers, freshness and rival rules decide what these records can change; none of them is touched here.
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


LIMIT = ("An estimate, not a measurement of the product: no source measured this product, so the lowest figure among the measured models behind it is used. "
         "The product may behave differently.")


def _reliability(observed: Iterable[Dict[str, Any]]) -> Dict[str, List[EvidenceRecord]]:
    rows = [r["observation"] | {"canonical_key": r.get("canonical_key"), "also_keys": r["observation"].get("also_keys")} for r in observed if r["source_id"] == apimodels_snapshot.SOURCE_ID]
    out: Dict[str, List[EvidenceRecord]] = {}
    for product in sorted({*DEVELOPER, *NAMES, *EXPLICIT}):
        if product in DEVELOPER or product in EXPLICIT:
            found = [o for o in rows if (in_family(product, o["canonical_key"]) or any(in_family(product, k) for k in o.get("also_keys") or [])) and o["category"] == "language"]
        else:
            found = [o for o in rows if o["name"] in NAMES[product]]
        if not found:
            continue
        low = min(found, key=lambda o: (o["success_percent"], o["name"]))
        out[product] = [EvidenceRecord(
            metric="reliability", value=round(low["success_percent"] / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot), estimated for the product",
            tier=T1, model_id=product, date=min(o["snapshot_date"] for o in found), kind="telemetry", url=apimodels_snapshot.URL,
            method=(f"lowest of {len(found)} models' published APIMODELS 30-day gateway success rates ({low['name']} {low['success_percent']:g}%); snapshot "
                    f"{low['snapshot_date']}; reporting period unknown; sample size unknown"),
            rationale=f"{LIMIT} {apimodels_snapshot.LIMITS}")]
    return out


def _quality(observed: List[Dict[str, Any]], current: Optional[Set[str]]) -> Dict[str, List[EvidenceRecord]]:
    chosen: Dict[tuple, List[tuple]] = {}
    for r, why in epoch.assess(observed):
        if why is not None or (current is not None and r["canonical_key"] not in current):
            continue
        o = r["observation"]
        spec = epoch.BENCHMARKS[o["file"]]
        chosen.setdefault((r["canonical_key"], spec["scope"]), []).append((o["score"] * o["scale"], r["canonical_key"], parse_date(o["evaluated_at"]).isoformat(), spec))
    out: Dict[str, List[EvidenceRecord]] = {}
    for product in [*DEVELOPER, *EXPLICIT]:
        for scope in sorted({s for _, s in chosen}):
            found = [x for (key, s), rows in chosen.items() if s == scope and in_family(product, key) for x in rows]
            if not found:
                continue
            low = min(found, key=lambda x: (x[0], x[1]))
            spec = low[3]
            out.setdefault(product, []).append(EvidenceRecord(
                metric="quality", value=round(low[0], 6), unit="0-1 benchmark success rate", source=f"{spec['name']} ({epoch.ATTRIBUTION}), estimated for the product", tier=T1,
                model_id=product, date=min(x[2] for x in found), scope=scope, kind="benchmark", url=spec["page"], sample_size=None,
                method=f"lowest of {len(found)} current models' Epoch AI scores on {spec['name']} ({low[1]} {low[0]:.3f}); one chosen result per model",
                rationale=f"{LIMIT} {spec['covers']}."))
    return out


def records(observed: List[Dict[str, Any]], current_keys: Optional[Set[str]] = None) -> Dict[str, List[EvidenceRecord]]:
    from app.services.model_intel import snippet_metrics
    out: Dict[str, List[EvidenceRecord]] = {}
    for found in (_reliability(observed), _quality(observed, current_keys), snippet_metrics.product_records()):
        for product, rows in found.items():
            out.setdefault(product, []).extend(rows)
    return out
