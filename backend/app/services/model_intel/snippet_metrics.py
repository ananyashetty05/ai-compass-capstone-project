"""Instruction following and safety evidence for the approved products (and three catalogue models), from the owner-supplied table in ``data/snippet_metrics.json``.

How each reaches the UNCHANGED ER-PCR cells, as ESTIMATES with named processes (tier T1: "estimate with a named process and rationale"), never as measurements:

  safety -> the Risk cell. A risk record holds EXPOSURE (higher = riskier) and the cell inverts it, so exposure = 1 - (Artificial Analysis Safety Index / 100). That is
            the only conversion; it is not combined with any other benchmark.
  instruction following -> the Quality cell, scoped to the task types where following precise instructions is the work (question answering, writing, summarising,
            analysis, research, education). It is NOT given to coding, maths or reasoning, which keep their own task benchmarks, so two quality records never compete
            for the same task. The figure is IFBench's mean accuracy over the listed variants.

Provenance is stated on every record: a variant-level proxy from the owner's table, a secondary-source transcription, primary verification pending, no sample size.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

from app.services.model_intel import epoch
from app.services.routing_engine.evidence import T1, EvidenceRecord

PATH = Path(__file__).resolve().parents[2] / "data" / "snippet_metrics.json"
AA = "https://artificialanalysis.ai/evaluations/artificial-analysis-safety-index"
IFBENCH = "https://artificialanalysis.ai/evaluations/ifbench"
PROVENANCE = ("Supplied by the project owner as a table (2026-12-02); a variant-level proxy and a secondary-source transcription, with primary leaderboard verification "
              "pending. No sample size or test date was supplied.")


@lru_cache(maxsize=1)
def load() -> Dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


def _safety(data: Dict[str, Any], model_id: str, scope_note: str) -> EvidenceRecord:
    s = data["safety"]
    exposure = round(1 - s["value"] / 100, 6)
    return EvidenceRecord(
        metric="risk", value=exposure, unit="0-1 exposure (1 - Safety Index / 100)", source="Artificial Analysis Safety Index (owner-supplied transcription)", tier=T1, model_id=model_id,
        evidence_class="PROXY", date=load()["supplied"], method=f"exposure = 1 - Artificial Analysis Safety Index / 100 = 1 - {s['value']:g}/100 ({s['variants']}, mean of {s['mean_of']})", kind="privacy", url=AA,
        rationale=f"{scope_note} {PROVENANCE} The Index measures how reliably a model refuses harmful requests without refusing harmless ones.")


# ── estimates derived from the owner's figures (named processes, never measurements) ─────────────────────────────────────────────
ALIAS = {"eco/claude-code": "eco/claude", "eco/codex": "eco/chatgpt"}                # the developer's own coding product: the same developer's figure
DEVELOPER_OF = {"eco/claude": "anthropic", "eco/chatgpt": "openai", "eco/gemini": "google", "eco/deepseek": "deepseek", "eco/grok": "xai"}
FAMILY = {"anthropic": r"claude", "openai": r"gpt-\d", "google": r"gemini-", "deepseek": r"deepseek-[4-9]", "xai": r"grok-"}
NOT_CHAT = re.compile(r"embedding|tts|transcribe|live|omni|image|vision|audio|translate|robotics|agent|code|build", re.I)
MIN_COVERAGE = 0.5


VARIANT_SUFFIXES = {"free", "batch", "extended", "online", "nitro", "floor", "thinking", "exacto", "beta"}


def own_ids(offerings: Iterable[str]) -> List[str]:
    """A model's own provider ids: not a ``:free``, ``:batch`` or similar variant route, and at most one namespace. Ids such as ``bulbul:v4-flash`` are the model itself."""
    offerings = list(offerings)
    own = sorted({o for o in offerings if o.partition(":")[2] not in VARIANT_SUFFIXES and o.count("/") <= 1})
    return own or sorted(offerings)                       # a model reached only by a ``:free`` or ``:batch`` route: that route is the model's only id, so an estimate sits on it


# Names of models that are not chat models whatever their catalogue track says: embedders and encoders, speech, translation, image and music generators, and research checkpoints.
NON_CHAT_NAME = re.compile(r"embed|rerank|\bbge[- ]|tts|transcribe|translate|tokenizer|image|encoder|llara|segvol|eurobert|harrier|jukebox|roberta|webglm|glm-(?:2b|10b|chinese)|bd-coder|whisper|\bclip\b", re.I)
CHAT_CAPABILITIES = {"reasoning", "tool_calling", "structured_output", "image_understanding", "audio_input", "file_input", "chat", "text-generation", "code", "coding", "function-calling"}


def by_developer() -> Dict[str, Dict[str, Any]]:
    out = {}
    for product, slug in DEVELOPER_OF.items():
        d = load()["products"][product]
        out[slug] = {"if": d["instruction_following"]["value"], "safety": d["safety"]["value"], "if_variants": d["instruction_following"]["variants"],
                     "safety_variants": d["safety"]["variants"]}
    return out


def in_family(key: str) -> bool:
    slug, _, tail = key.partition(":")
    return slug in FAMILY and bool(re.match(FAMILY[slug], tail)) and not NOT_CHAT.search(tail)


def _listed(product: str):
    from app.services.model_intel import product_evidence
    return product_evidence.EXPLICIT.get(product)


# Products whose IFBench and safety figures must NOT be borrowed from the developers of the models they route to: Perplexity is a search product with its own
# models and publishes neither figure for them (checked 2026-12-02: its docs, Artificial Analysis, search). Shown as not published.
NO_PROXY = {"eco/perplexity", "eco/github-copilot", "eco/groq"}


def estimate_for(product: str) -> Dict[str, Any]:
    """Lowest developer figure among the models a product officially lists that HAVE a figure, when at least half of the listed models have one."""
    if product in NO_PROXY:
        return {}
    keys = _listed(product)
    if not keys:
        return {}
    proxies = by_developer()
    covered = [k for k in keys if k.split(":")[0] in proxies and in_family(k)]
    if not covered or len(covered) / len(keys) < MIN_COVERAGE:
        return {}
    pick = lambda field: min(proxies[k.split(":")[0]][field] for k in covered)
    label = f"lowest of the developer figures for {len(covered)} of the {len(keys)} models it lists"
    return {"instruction_following": {"value": pick("if"), "variants": label}, "safety": {"value": pick("safety"), "variants": label}}


def display(product_id: str) -> Dict[str, Any]:
    src = ALIAS.get(product_id, product_id)
    given = load()["products"].get(src)
    if given:
        return given if src == product_id else {**given, "alias_of": src}
    return estimate_for(product_id)


def _proxy_safety(model_id: str, value: float, basis: str) -> EvidenceRecord:
    return EvidenceRecord(
        metric="risk", value=round(1 - value / 100, 6), unit="0-1 exposure (1 - Safety Index / 100)", source="Artificial Analysis Safety Index (owner-supplied), estimated by proxy", tier=T1,
        model_id=model_id, date=load()["supplied"], kind="privacy", url=AA, evidence_class="PROXY",
        method=f"exposure = 1 - Safety Index / 100 = 1 - {value:g}/100, where {basis}",
        rationale=f"An estimate by proxy, not a measurement of this model: {basis}. {PROVENANCE}")


def _proxy_if(model_id: str, value: float, basis: str) -> List[EvidenceRecord]:
    return [EvidenceRecord(
        metric="quality", value=round(value / 100, 6), unit="0-1 benchmark success rate", source="IFBench instruction following (owner-supplied), estimated by proxy", tier=T1,
        model_id=model_id, date=load()["supplied"], scope=scope, kind="benchmark", url=IFBENCH, evidence_class="PROXY", method=f"IFBench mean accuracy {value:g}%, where {basis}",
        rationale=f"Instruction following is applied to {scope} tasks only. An estimate by proxy, not a measurement of this model: {basis}. {PROVENANCE}")
        for scope in load()["instruction_following_scopes"]]


def product_records() -> Dict[str, List[EvidenceRecord]]:
    out: Dict[str, List[EvidenceRecord]] = {}
    snap = load()
    for product, d in snap["products"].items():
        rows = [_safety(d, product, "An estimate for the product from the variants named, not a measurement of the product.")]
        i = d["instruction_following"]
        for scope in snap["instruction_following_scopes"]:
            rows.append(EvidenceRecord(
                metric="quality", value=round(i["value"] / 100, 6), unit="0-1 benchmark success rate", source="IFBench instruction following (owner-supplied), estimated for the product",
                tier=T1, model_id=product, date=snap["supplied"], scope=scope, kind="benchmark", url=IFBENCH, evidence_class="PROXY",
                method=f"IFBench mean accuracy over {i['variants']} (arithmetic mean of the variants listed in the owner's table)",
                rationale=f"Instruction following is applied to {scope} tasks only. An estimate for the product from its variants. {PROVENANCE}"))
        out[product] = rows
    for alias, source in ALIAS.items():                                   # the developer's own coding product carries the developer's figure
        d = snap["products"][source]
        basis = f"{alias.removeprefix('eco/')} is the same developer's own product, so the developer's figure ({d['safety']['variants']}) is used"
        out[alias] = [_proxy_safety(alias, d["safety"]["value"], basis), *_proxy_if(alias, d["instruction_following"]["value"], basis)]
    # GitHub Copilot and Groq used to get the lowest developer figure among the models they list. They offer models of several developers, so no figure
    # describes the product: rejected and left UNKNOWN (evidence audit 2026-12-02).
    return out


def model_records(offerings_by_key: Dict[str, List[str]], current_keys: Optional[Set[str]] = None) -> Dict[str, List[EvidenceRecord]]:
    """Exact single-model Safety Index figures first; then, for every OTHER current chat model of the five developers, the developer's figure as a labelled proxy."""
    out: Dict[str, List[EvidenceRecord]] = {}
    exact = {}
    for d in load()["products"].values():
        s = d["safety"]
        if "model_key" in s:
            exact[s["model_key"]] = (d, s)
    proxies = by_developer()
    for key, offerings in offerings_by_key.items():
        slug = key.split(":")[0]
        ids = own_ids(offerings)
        if not ids:
            continue
        if key in exact:
            d, s = exact[key]
            for model_id in epoch.offering_ids(key.split(":", 1)[1], ids):
                out.setdefault(model_id, []).append(_safety(d, model_id, f"The Index figure for {s['model_name']} itself."))
        if slug in proxies and in_family(key) and (current_keys is None or key in current_keys):
            p = proxies[slug]
            basis = f"{slug} models take the developer's table figures (Safety Index {p['safety_variants']}; IFBench {p['if_variants']})"
            for model_id in ids:
                if not (key in exact and any(r.metric == "risk" for r in out.get(model_id, []))):
                    out.setdefault(model_id, []).append(_proxy_safety(model_id, p["safety"], basis))
                out.setdefault(model_id, []).extend(_proxy_if(model_id, p["if"], basis))
    return out
