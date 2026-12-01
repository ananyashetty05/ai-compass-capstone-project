"""ONE record of a model's six evaluation metrics, for every screen. It reads the SAME evidence store ER-PCR reads; no ranking happens here.

  1 task success            benchmark success rate per task type             -> quality
  2 operational success     share of requests that succeed, per offering     -> reliability
  3 cost                    published prices, measured cost, access class    -> cost
  4 context window          tokens                                           -> task fit (eligibility)
  5 capability support      supported / unsupported / unknown                -> task fit (eligibility)
  6 instruction following and safety benchmarks, kept apart                   -> quality / risk, only where the evidence rules allow

Every value carries its source, date, scope and how ER-PCR may use it (``use``); a missing value says why and is never zero. Other figures the sources
publish (general indices, speed, time to first token) stay in the registry as history and are not model metrics. Latency stays an ER-PCR objective.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, List, Optional

from app.data import product_facts
from app.services.model_intel import snippet_metrics
from app.services.routing_engine.evidence import RANKABLE_MIN, TIER_NAME, effective_tier, freshness
from app.services.routing_engine.observed import MIN_SAMPLES
from app.services.routing_engine.policy import POLICY

DIMENSIONS = (
    {"key": "task_success", "label": "Task success", "objective": "quality", "keys": ("task_success",)},
    {"key": "operational_success", "label": "Operational success", "objective": "reliability", "keys": ("operational_success",)},
    {"key": "cost", "label": "Cost", "objective": "cost", "keys": ("price_input", "price_output", "price_cached", "price_cache_write", "request_cost", "access")},
    {"key": "context_window", "label": "Context window", "objective": "task fit", "keys": ("context_window",)},
    {"key": "capabilities", "label": "Capability support", "objective": "task fit", "keys": ("capabilities",)},
    {"key": "behaviour", "label": "Instruction following and safety", "objective": "quality / risk", "keys": ("instruction_following", "safety")},
)
ORDER = tuple(k for d in DIMENSIONS for k in d["keys"])
LABELS = {"task_success": "Task success rate", "operational_success": "Operational success rate", "price_input": "Input price", "price_output": "Output price",
          "price_cached": "Cached input price", "price_cache_write": "Cache write price", "request_cost": "Measured request cost", "access": "Access and plan",
          "context_window": "Context window", "capabilities": "Capability support", "instruction_following": "Instruction-following benchmark", "safety": "Safety benchmark"}
ACCESS_TEXT = {"completely_free": "Free", "free_tier_limited": "Free tier (limited)", "pay_as_you_go": "Pay as you go", "paid_subscription": "Paid subscription",
               "self_hosted_open_weight": "Open weights, self-hosted"}
# label -> (modality list, modality) or (capability keys, supported parameters)
MODALITIES = (("Text input", "input_modalities", "text"), ("Text output", "output_modalities", "text"), ("Image input", "input_modalities", "image"),
              ("Audio input", "input_modalities", "audio"), ("Audio output", "output_modalities", "audio"), ("Video input", "input_modalities", "video"))
FEATURES = (("Tool calling", "tool_calling", {"tools"}), ("Structured output", "structured_output", {"structured_outputs"}), ("Reasoning", "reasoning", {"reasoning"}))


def _metric(key: str, status: str, display: str, *, use: str = "display_only", value: Optional[float] = None, unit: Optional[str] = None, source: Optional[str] = None,
            url: Optional[str] = None, verified_at: Optional[str] = None, fresh: Optional[str] = None, offering: Optional[str] = None, method: Optional[str] = None,
            note: Optional[str] = None, **extra: Any) -> Dict[str, Any]:
    return {"key": key, "label": LABELS[key], "status": status, "use": use, "display": display, "value": value, "unit": unit, "source": source, "url": url,
            "verified_at": verified_at, "freshness": fresh, "offering": offering, "method": method, "note": note, **extra}


def unavailable(key: str, why: str) -> Dict[str, Any]:
    return _metric(key, "unavailable", "No verified data", use="unavailable", note=why)


def not_applicable(key: str, why: str) -> Dict[str, Any]:
    return _metric(key, "not_applicable", "Does not apply", use="not_applicable", note=why)


def _recorded(key: str, status: str, display: str, kind: str, verified_at: Optional[str], today: Optional[date], *, use: str = "display_only", **kw: Any) -> Dict[str, Any]:
    day = str(verified_at)[:10] if verified_at else None
    fresh = freshness(day, POLICY.freshness_for(kind), today)
    return _metric(key, "stale" if fresh == "stale" else status, display, use="stale" if fresh == "stale" and use != "display_only" else use, verified_at=day, fresh=fresh, **kw)


def per_1k(per_million: float) -> float:
    return per_million / 1000.0


def money(value: float) -> str:
    text = f"{value:.7f}".rstrip("0").rstrip(".")
    return "$" + (text or "0")


# ── evidence the router itself reads ─────────────────────────────────────────
KIND = {"quality": "benchmark", "reliability": "telemetry", "risk": "privacy", "cost": "pricing"}


def _tier(r: Any, today: Optional[date]) -> tuple:
    fresh = freshness(r.date, POLICY.freshness_for(r.kind or KIND[r.metric]), today)
    return effective_tier(r.tier, fresh), fresh


def _result(*, scope: str, value: Optional[float], use: str, source: str, url: Optional[str], day: Optional[str], note: str, setting: Optional[str] = None,
            sample_size: Optional[int] = None) -> Dict[str, Any]:
    return {"scope": scope, "value": value, "display": "No valid score" if value is None else f"{value * 100:.1f}%", "use": use, "source": source, "url": url,
            "verified_at": day, "note": note, "setting": setting, "sample_size": sample_size}


def _from_store(out: Dict[str, Dict[str, Any]], model_ids: List[str], store: Dict[str, list], today: Optional[date], shown_only: List[Dict[str, Any]] = ()) -> None:
    records = [r for i in model_ids for r in store.get(i, [])]
    results, seen = [], set()
    ifb = [r for r in records if r.metric == "quality" and r.source.startswith("IFBench")]
    if ifb:                                                        # instruction following is its own tile; it is still quality evidence for its task types
        r = ifb[0]
        out["instruction_following"] = _metric(
            "instruction_following", "estimated", f"{r.value * 100:g}% mean accuracy (IFBench)", use="rankable", value=r.value, unit="IFBench mean accuracy, 0-1", source=r.source, url=r.url,
            verified_at=r.date, method=f"{r.method}. Quality evidence for {', '.join(sorted({x.scope for x in ifb}))} tasks only", note=r.rationale)
    for r in (r for r in records if r.metric == "quality" and not r.source.startswith("IFBench")):
        identity = (r.scope, r.source, r.value, r.date, r.plan)              # the same result attached to two ids of one model is listed once
        if identity in seen:
            continue
        seen.add(identity)
        tier, fresh = _tier(r, today)
        use = "display_only" if tier < RANKABLE_MIN else "stale" if fresh == "stale" else "rankable"
        results.append(_result(scope=r.scope, value=r.value, use=use, source=r.source, url=r.url, day=r.date, note=r.rationale or r.method or "", setting=r.plan, sample_size=r.sample_size))
    results += [dict(x) for x in shown_only if (x["scope"], x["source"], x["value"], x["verified_at"], x["setting"]) not in seen]
    if results:
        results.sort(key=lambda x: (x["use"] != "rankable", x["scope"], str(x["setting"])))
        ranks = [x for x in results if x["use"] in ("rankable", "stale")]
        single = results[0] if len(results) == 1 else None
        out["task_success"] = _metric(
            "task_success", "documented" if any(x["use"] == "rankable" for x in results) else "stale" if ranks else "reference",
            " · ".join(f"{x['scope'].replace('_', ' ').capitalize()} {x['display']}" for x in (ranks or results)), value=single["value"] if single else None,
            use="rankable" if any(x["use"] == "rankable" for x in results) else "stale" if ranks else "display_only", unit="benchmark success rate, per task type",
            source="; ".join(sorted({x["source"] for x in (ranks or results)})), url=single["url"] if single else None, verified_at=max((x["verified_at"] or "" for x in results)) or None,
            note="Each figure is one benchmark and counts only for its own task type. Figures are never combined." if ranks else "Shown only: " + results[0]["note"], results=results)
    for dim, key in (("reliability", "operational_success"), ("cost", "request_cost"), ("risk", "safety")):
        found = [r for r in records if r.metric == dim]
        if not found:
            continue
        r = max(found, key=lambda x: (x.tier, str(x.date or "")))
        tier, _ = _tier(r, today)
        shown = {"reliability": f"{r.value * 100:.1f}%", "cost": f"{money(r.value)} per request", "risk": f"Recorded exposure {r.value:g} (0 = none, 1 = highest)"}[dim]
        out[key] = _recorded(key, TIER_NAME[tier].replace("unverified_estimate", "unverified").replace("estimate", "estimated"), shown, r.kind or KIND[dim], r.date, today,
                             use="rankable" if tier >= RANKABLE_MIN else "display_only", value=r.value, unit=r.unit, source=r.source, url=r.url, method=r.method,
                             note=" ".join(x for x in (r.rationale, "" if r.scope == "all" else f"For {r.scope} tasks only.") if x) or None)


def _from_telemetry(out: Dict[str, Dict[str, Any]], model_ids: List[str], observed: Dict[str, Any]) -> None:
    stats = next((observed[i] for i in model_ids if i in observed and observed[i].samples >= MIN_SAMPLES), None)
    if stats is not None and stats.success_lower_bound is not None:
        out["operational_success"] = _metric(
            "operational_success", "measured", f"{stats.success_lower_bound * 100:.1f}% (lower bound)", use="rankable", value=stats.success_lower_bound,
            unit="share of successful requests, Wilson lower bound", source="AI Compass telemetry", fresh="fresh",
            note=f"{stats.samples} requests run through AI Compass in the last {stats.window_days} days")


def _base() -> Dict[str, Dict[str, Any]]:
    return {
        "task_success": unavailable("task_success", "No dated benchmark result is established for this exact model on a coding, maths or reasoning test."),
        "operational_success": unavailable("operational_success", f"No success rate is measured for this exact offering (at least {MIN_SAMPLES} requests through AI Compass are "
                                           "needed). Another gateway's rate is not transferred to it."),
        "request_cost": unavailable("request_cost", f"Needs token counts from at least {MIN_SAMPLES} real requests. For each query, the router estimates cost from the endpoint's prices."),
        "instruction_following": unavailable("instruction_following", "No usable, independently run IFEval or IFBench result was found for this model."),
        "safety": unavailable("safety", "No usable HarmBench or StrongREJECT result was found for this model. This does not mean it is unsafe, or that it is safe."),
    }


def _finish(metrics: Dict[str, Dict[str, Any]], offerings: List[Dict[str, Any]], kind: str) -> Dict[str, Any]:
    items = {k: metrics.get(k) or unavailable(k, "Not recorded.") for k in ORDER}
    known = lambda d: any(items[k]["status"] not in ("unavailable", "not_applicable") for k in d["keys"])
    return {"kind": kind, "metrics": items, "offerings": offerings, "dimensions": [{**d, "keys": list(d["keys"])} for d in DIMENSIONS],
            "available": sum(known(d) for d in DIMENSIONS), "applicable": len(DIMENSIONS), "pricing_classes": sorted({o["pricing_class"] for o in offerings}) or ["unknown"]}


# ── approved products and application entries ───────────────────────────────
def for_product(model: Any, *, store: Optional[Dict[str, list]] = None, observed: Optional[Dict[str, Any]] = None, today: Optional[date] = None) -> Dict[str, Any]:
    """A product or platform from the approved list (not a single API model). A model's figures are never assigned to a product."""
    platform = model.entry_type == "inference_model"
    why_price = ("A platform that hosts many models: the token price depends on the model you call. See Discovered models for per-model prices." if platform
                 else "A product you use through its own plan. It is not billed per token.")
    metrics = _base()
    metrics["task_success"] = (not_applicable("task_success", "A media tool: the supplied benchmarks test text, code, maths and reasoning, so they do not apply to image, video, music or voice generation.")
                               if model.model_id.removeprefix("eco/") in NO_TOKEN_CONTEXT else
                               unavailable("task_success", "No benchmark measures this product as a whole, and a model's figure is not assumed to describe it."))
    for key in ("price_input", "price_output", "price_cached", "price_cache_write", "request_cost"):
        metrics[key] = not_applicable(key, why_price)
    access = ACCESS_TEXT.get(model.pricing_category or "")
    metrics["access"] = (_recorded("access", "documented", access, "pricing", (model.metric_dates or {}).get("pricing"), today, use="rankable", source=model.provider_source or model.external_url,
                                   url=model.provider_source or model.external_url, note="Documented access class from the approved list; not a price.") if access
                         else unavailable("access", "No documented plan or free tier is recorded for this product."))
    official = product_facts.for_product(model.model_id)
    said = {f["field"]: f for f in official.get("facts", [])}
    read_on, blank = official.get("retrieved"), official.get("blank", {})
    access_use = "rankable" if access else "display_only"
    if "plans" in said:
        f = said["plans"]
        metrics["access"] = _recorded("access", "documented", f"{access + ': ' if access else ''}{f['text']}", "pricing", read_on, today, use=access_use, source=f["url"], url=f["url"],
                                      note=f"Read from the official page, which says: “{f['quote']}” Plan prices are shown to you; the router ranks cost by access class only.")
    elif access and "free" in said:
        f = said["free"]
        metrics["access"] = _recorded("access", "documented", f"{access}. {f['text']}", "pricing", read_on, today, use=access_use, source=f["url"], url=f["url"],
                                      note=f"The official page says: “{f['quote']}”" + (f" {blank['plans']}" if blank.get("plans") else ""))
    metrics["context_window"] = (_metric("context_window", "documented", f"{model.context_window:,} tokens", use="eligibility", value=model.context_window, unit="tokens")
                                 if model.context_window else not_applicable("context_window", "A media tool: it works on images, video or audio, so a token context window does not apply.")
                                 if model.model_id.removeprefix("eco/") in NO_TOKEN_CONTEXT else unavailable("context_window", "Not published for this product."))
    limit = said.get("limits")
    if limit and "context window" in limit["text"].lower() and not model.context_window:      # it differs by plan or model: shown as stated, never as one number
        metrics["context_window"] = _recorded("context_window", "documented", limit["text"], "capability", limit.get("retrieved") or read_on, today, source=limit["url"], url=limit["url"],
                                              note=f"The official page says: “{limit['quote']}” It differs by plan or model, so routing does not filter on it.")
    caps = list(model.capabilities or [])
    metrics["capabilities"] = (_metric("capabilities", "documented", ", ".join(c.replace("-", " ").replace("_", " ") for c in caps), use="eligibility", source="Approved list",
                                       note="Features from the vendor's own description, used for task fit. They are not a quality score.",
                                       states=[{"label": c, "state": "supported"} for c in caps])
                               if caps else unavailable("capabilities", "No documented capability is recorded for this product."))
    if model.model_id.removeprefix("eco/") in NO_TOKEN_CONTEXT:                    # media tools are not graded on chat benchmarks
        for key in ("instruction_following", "safety"):
            metrics[key] = not_applicable(key, "A media tool: instruction following and the chat safety benchmark do not apply to image, video, music or voice generation.")
    given = snippet_metrics.display(model.model_id)
    if given:
        i = given["instruction_following"]
        scopes = ", ".join(snippet_metrics.load()["instruction_following_scopes"])
        metrics["instruction_following"] = _metric(
            "instruction_following", "estimated", f"{i['value']:g}% mean accuracy (IFBench)", use="rankable", value=round(i["value"] / 100, 6), unit="IFBench mean accuracy, 0-1",
            source="IFBench via Artificial Analysis (owner-supplied)", url=snippet_metrics.IFBENCH, verified_at=snippet_metrics.load()["supplied"],
            method=f"Arithmetic mean of {i['variants']} in the owner's table, used as quality evidence for {scopes} tasks only",
            note=f"A variant-level proxy for the product, not a measurement of the product. {snippet_metrics.PROVENANCE}")
        if not model.context_window and given.get("context_window"):
            c = given["context_window"]
            metrics["context_window"] = _metric("context_window", "estimated", f"{c['value']:,} tokens ({c['variant']})", use="display_only", value=c["value"], unit="tokens",
                                                source="Owner-supplied table (API-variant proxy)", verified_at=snippet_metrics.load()["supplied"],
                                                note="An API-variant figure, not a confirmed consumer-app limit, so routing does not filter on it.") if metrics["context_window"]["status"] == "unavailable" else metrics["context_window"]
    _from_telemetry(metrics, [model.model_id], observed or {})
    _from_store(metrics, [model.model_id], store or {}, today)
    record = _finish(metrics, [], "platform" if platform else "product")
    record["facts"] = [{**f, "retrieved": f.get("retrieved") or read_on} for f in official.get("facts", [])]
    record["blank"] = blank
    return record


# ── API models: from the discovery entry, which keeps every source separate ──
_PRICE_RANK = {"official_docs": 0, "curated": 0, "openrouter": 1, "artificial_analysis": 2}


# Image, video, music and voice tools generate media, not tokens of text, so a token context window does not apply to them.
NO_TOKEN_CONTEXT = {"nano-banana", "firefly", "gpt-image-1", "midjourney", "dall-e-3", "flux", "sora", "runway-gen-3", "kling", "gemini-omni", "higgsfield", "suno", "elevenlabs",
                    "lyria", "mureka", "cartesia", "gpt-live"}


def pool_context(metrics: Dict[str, Dict[str, Any]], windows: List[int]) -> None:
    """A product that lists no models and publishes no window: the 10th percentile of the windows the catalogue publishes for chat models, shown as an estimate."""
    if metrics["context_window"]["status"] != "unavailable" or len(windows) < 10:
        return
    w = sorted(windows)[len(windows) // 10]
    metrics["context_window"] = _metric(
        "context_window", "estimated", f"{w:,} tokens (estimate)", use="display_only", value=w, unit="tokens", source="Catalogue, estimated by pool proxy",
        note=f"The product publishes no context window and no model list. The 10th percentile of the {len(windows)} windows the catalogue publishes for chat models is used. Routing does not filter on it.")


def product_context(metrics: Dict[str, Dict[str, Any]], listed: List[Dict[str, Any]]) -> None:
    """A product that officially lists its models and publishes no window of its own: the range of those models' windows, shown as an estimate and never filtered on."""
    if metrics["context_window"]["status"] != "unavailable":
        return
    sizes = sorted(e["context_window"] for e in listed if e.get("context_window"))
    if not sizes:
        return
    metrics["context_window"] = _metric(
        "context_window", "estimated", f"{sizes[0]:,} to {sizes[-1]:,} tokens, by model", use="display_only", value=sizes[0], unit="tokens",
        source="Catalogue (OpenRouter and provider data)",
        note=f"The app publishes no context window of its own. These are the windows of the {len(sizes)} current models behind it, from the catalogue (lowest first). The app's real limit may differ, so routing does not filter on it.")


def is_chat_entry(entry: Dict[str, Any]) -> bool:
    caps = {str(c).lower() for c in entry.get("capabilities") or []}
    out = set(entry.get("output_modalities") or ["text"])
    named = f"{entry.get('key', '')} {entry.get('name', '')}".lower()
    if entry.get("track") and entry["track"] != "text":
        return False                                                   # the catalogue's own track: embedding, image, audio or video
    return "text" in out and not (caps & {"embedding", "reranking", "text-to-speech", "speech-to-text", "image-generation", "video-generation", "audio-generation"}) \
        and not re.search(r"embed|rerank|\bbge[- ]|reranker|\bclip\b|\bwhisper\b|\btts\b|tokenizer|translate", named) \
        and not snippet_metrics.NON_CHAT_NAME.search(named)


def headline_price(prices: List[Dict[str, Any]], today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """The one price shown in a table column: a standard route with both prices, not listed at zero. Current beats out of date; then the developer's own list,
    then an aggregator's, then a reference price. Every other price stays listed under offerings."""
    usable = [p for p in prices if p["route_kind"] == "standard" and not p.get("note") and p["input_per_million"] is not None and p["output_per_million"] is not None]
    if not usable:
        return None
    return min(usable, key=lambda p: (freshness(p.get("retrieved_at"), POLICY.freshness_for("pricing"), today) == "stale", _PRICE_RANK.get(p["source"], 3),
                                      p["input_per_million"] + p["output_per_million"], str(p.get("route_id"))))


def pricing_class(inp: Optional[float], out: Optional[float], source: Optional[str] = None) -> str:
    """From the prices a source lists for ONE offering. A missing price is unknown, never free. "free" repeats a listed zero: ER-PCR still does not treat an
    aggregator's zero as a verified cost of zero."""
    if inp is None or out is None or inp < 0 or out < 0 or (source == "artificial_analysis" and inp == out == 0):     # a reference is not an offering
        return "unknown"
    return "free" if inp == 0 and out == 0 else "paid"


def capability_states(entry: Dict[str, Any]) -> List[Dict[str, str]]:
    """Supported only where a source says so, unsupported only where the registry records that, otherwise unknown. Nothing is read from a name."""
    recorded = entry.get("capability_status") or {}
    listed, parameters = set(entry.get("capabilities") or []), set(entry.get("supported_parameters") or [])
    out = [{"label": label, "state": "supported" if modality in (entry.get(field) or []) else "unknown"} for label, field, modality in MODALITIES]
    for label, key, names in FEATURES:
        state = recorded.get(key)
        out.append({"label": label, "state": state if state in ("supported", "unsupported") else "supported" if key in listed or names & parameters else "unknown"})
    return out


def _offering(p: Dict[str, Any], today: Optional[date]) -> Dict[str, Any]:
    each = lambda v: None if v is None else per_1k(v)
    return {"source": p["source"], "label": p["label"], "route_id": p["route_id"], "route_kind": p["route_kind"], "pricing_class": pricing_class(p["input_per_million"], p["output_per_million"], p["source"]), "currency": "USD", "unit": "per 1K tokens",
            "input_per_1k": each(p["input_per_million"]), "output_per_1k": each(p["output_per_million"]), "cached_input_per_1k": each(p.get("cache_read_per_million")),
            "cache_write_per_1k": each(p.get("cache_write_per_million")),
            "input_per_million": p["input_per_million"], "output_per_million": p["output_per_million"], "verified_at": p.get("retrieved_at"),
            "freshness": freshness(p.get("retrieved_at"), POLICY.freshness_for("pricing"), today), "note": p.get("note"), "basis": p.get("basis")}


def for_api_model(entry: Dict[str, Any], *, store: Optional[Dict[str, list]] = None, observed: Optional[Dict[str, Any]] = None, today: Optional[date] = None) -> Dict[str, Any]:
    prices = entry.get("prices") or []
    candidate = bool(entry.get("routing_candidate"))
    metrics = _base()
    head = headline_price(prices, today)
    if head:
        where = f"{head['label']}" + (f" · {head['route_id']}" if head.get("route_id") else "")
        reference = head["source"] == "artificial_analysis"
        for key, field in (("price_input", "input_per_million"), ("price_output", "output_per_million"), ("price_cached", "cache_read_per_million"),
                           ("price_cache_write", "cache_write_per_million")):
            raw = head.get(field)
            if raw is None:
                metrics[key] = unavailable(key, f"This price list does not state a {LABELS[key].lower()}.")
                continue
            note = f"Published as {money(raw)} per 1M tokens; shown per 1K (divided by 1,000)." + (
                " A model-level reference, not necessarily what your provider charges." if reference else
                " For each query, the router turns this endpoint's input and output prices into an estimated request cost. It is not a billed amount.")
            ranks = not reference and key in ("price_input", "price_output")
            metrics[key] = _recorded(key, "reference" if reference else "documented", f"{money(per_1k(raw))} / 1K", "pricing", head.get("retrieved_at"), today,
                                     use="rankable" if ranks else "display_only", value=per_1k(raw), unit="USD per 1K tokens", source=head["label"], offering=where, note=note)
    else:
        why = "No source publishes a usable token price for this model." if not prices else "Only zero, batch or free routes are listed; they are not treated as a verified standard price."
        for key in ("price_input", "price_output", "price_cached", "price_cache_write"):
            metrics[key] = unavailable(key, why)
    metrics["access"] = (_metric("access", "documented", "API access", note="Reached through a provider's API.") if entry.get("model_ids") else unavailable("access", "No access route is recorded."))

    updated = f"Catalogue record updated {entry['updated_at']} (not a verification date)." if entry.get("updated_at") else "The record has no update date."
    window = entry.get("context_window")
    metrics["context_window"] = (_metric("context_window", "documented", f"{window:,} tokens", use="eligibility" if candidate else "display_only", value=window, unit="tokens",
                                         source="Model catalogue", note=f"Total context, not the output limit. {updated}")
                                 if window else _metric("context_window", "estimated", f"{entry['context_window_estimate']['value']:,} tokens (estimate)", use="display_only",
                                                        value=entry["context_window_estimate"]["value"], unit="tokens", source="Catalogue, estimated by developer proxy",
                                                        note=f"No source publishes this model's window. {entry['context_window_estimate']['basis']} It is an estimate, so routing does not filter on it.")
                                 if entry.get("context_window_estimate") else
                                 not_applicable("context_window", "Not a text model: it creates embeddings, speech, images or video, so a token context window does not apply.") if not is_chat_entry(entry)
                                 else unavailable("context_window", "No source publishes it for this model."))
    states = capability_states(entry)
    yes = [x["label"] for x in states if x["state"] == "supported"]
    metrics["capabilities"] = (_metric("capabilities", "documented", ", ".join(yes), use="eligibility" if candidate else "display_only", source="Model catalogue", states=states,
                                       note=f"{updated} Not listed by a source means unknown, not unsupported. Routing requires a capability verified in the registry.")
                               if yes else unavailable("capabilities", "No source documents a capability for this model."))
    followed = entry.get("instruction_results") or []
    if followed:
        best = followed[0]
        metrics["instruction_following"] = _metric(
            "instruction_following", "reference", "; ".join(f"{r['value']:.1f} ({r['model_version']})" for r in followed[:3]), unit="LiveBench instruction-following average",
            source="LiveBench, collected by Epoch AI (CC BY 4.0 attribution)", url=best["source"] if str(best.get("source") or "").startswith("https://") else None,
            note="Shown only: the file states no score scale and no test date, and Epoch did not run it." + (f" LiveBench version {best['version']}." if best.get("version") else ""))
    ids = [i["id"] for i in entry.get("model_ids") or []]
    _from_telemetry(metrics, ids, observed or {})
    _from_store(metrics, ids, store or {}, today, entry.get("task_results") or [])
    if not is_chat_entry(entry):                                           # embeddings, speech, image and video models are not graded on chat benchmarks
        for key in ("task_success", "instruction_following", "safety"):
            if metrics[key]["status"] == "unavailable":
                metrics[key] = not_applicable(key, "Not a chat model: it creates embeddings, speech, images or video, so chat benchmarks (task success, instruction following, safety) do not apply to it.")
    if metrics["task_success"]["status"] == "unavailable" and entry.get("epoch_results"):
        # Epoch has results for this exact model, but none on the three tests that count for a task type. They are shown, never ranked.
        scored = [r for r in entry["epoch_results"] if r.get("score") and r["score"] != "See the source columns"]
        if scored:
            metrics["task_success"] = _metric(
                "task_success", "reference", "; ".join(f"{r['benchmark']} {r['score']}" for r in scored[:2]) + (f" (+{len(scored) - 2} more)" if len(scored) > 2 else ""),
                unit="Epoch AI benchmark results", source="Epoch AI benchmarks (CC BY 4.0)",
                verified_at=max((r.get("evaluated_at") or "" for r in scored)) or None,
                note="Shown only: Epoch has results for this exact model, but none on the coding, maths or reasoning test used for ranking. Each is its own benchmark and none is averaged.")
    return _finish(metrics, [_offering(p, today) for p in prices], "api_model")


# ── loading helpers ─────────────────────────────────────────────────────────
def inputs(model_ids: List[str]) -> Dict[str, Any]:
    """The evidence store and telemetry the engine itself uses. Either may be empty; a failure to read means no value, never a default."""
    from app.services.routing_engine import observed as observed_mod, scoring
    try:
        observed = observed_mod.load_observed(model_ids) if model_ids else {}
    except Exception:
        observed = {}
    return {"store": scoring.default_store(), "observed": observed}
