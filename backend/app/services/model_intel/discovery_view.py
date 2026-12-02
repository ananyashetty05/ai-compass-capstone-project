"""Everything the external sources have discovered, as the Model Pool shows it. DISPLAY ONLY: nothing here adds a routing candidate or evidence.

One entry per canonical catalogue model, with every source's own price kept side by side (never averaged), plus Artificial Analysis listings that
match no catalogue model, each as its own clearly unmatched entry. Four states are reported separately and never implied by one another:
discovered (listed by a source), verified in the catalogue, executable (an adapter and a server key), and a routing candidate (published with a verified
capability; routing still applies every requirement of the request).
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.core.logging import get_logger
from app.services import benchmark_evidence
from app.services.model_intel import apimodels, epoch, epoch_models
from app.services.model_intel import normalize as N

logger = get_logger(__name__)
TTL_SECONDS = 900.0                                  # the view reads the whole observations table; a longer cache keeps database traffic (and a provider's monthly transfer allowance) low
ATTRIBUTION = "Benchmark, speed and reference-price data: Artificial Analysis (https://artificialanalysis.ai)"
SOURCE_NAMES = {"openrouter": "openrouter", "artificial_analysis": "artificial_analysis", "huggingface": "huggingface",
                "official_docs": "official_docs", "curated_snapshot": "curated"}
EXTERNAL = {"openrouter", "artificial_analysis", "huggingface", "official_docs"}
VERIFICATION_LABEL = {"officially_confirmed": "Confirmed by the developer", "corroborated": "Corroborated", "detected": "Unverified"}
SOURCE_FILTERS = ("all", "artificial_analysis", "openrouter", "both", "curated", "research", "unmatched", "unmatched_openrouter", "unmatched_research", "unmatched_sources")
PRICING_FILTERS = ("all", "free", "paid", "unknown")
STATUS_FILTERS = ("all", "published", "unverified", "deprecated", "executable", "verified_execution", "routing")
SORTS = ("name", "input", "output", "updated")
_cache: Dict[str, Any] = {"at": -1e12, "entries": None}
_lock = threading.Lock()


def reset_cache() -> None:
    with _lock:
        _cache.update(at=-1e12, entries=None)


def _day(value: Any) -> Optional[str]:
    return str(value)[:10] if value else None


def _route_kind(model_id: str) -> str:
    tail = model_id.lower().rsplit(":", 1)
    return tail[1] if len(tail) == 2 and tail[1] in ("batch", "free") else "standard"


def _price(source: str, label: str, route_id: Optional[str], inp: Any, out: Any, *, cache_read: Any = None, cache_write: Any = None, raw: Any = None,
           raw_unit: Optional[str] = None, retrieved_at: Any = None, basis: Optional[str] = None, kind: str = "standard") -> Optional[Dict[str, Any]]:
    if inp is None and out is None:
        return None                                              # no price recorded: nothing to show, and never zero
    zero = (inp or 0) == 0 and (out or 0) == 0
    return {"source": source, "label": label, "route_id": route_id, "route_kind": kind, "input_per_million": inp, "output_per_million": out,
            "cache_read_per_million": cache_read, "cache_write_per_million": cache_write, "unit": "USD per million tokens", "raw": raw or None, "raw_unit": raw_unit,
            "retrieved_at": _day(retrieved_at), "basis": basis,
            "note": "Listed at zero; not treated as a verified free price (zero routes are usually limited)." if zero else None}


def _comparable(p: Dict[str, Any]) -> bool:
    return p["route_kind"] == "standard" and p["input_per_million"] is not None and p["output_per_million"] is not None and not p["note"]


def conflicting(prices: List[Dict[str, Any]]) -> bool:
    """Do two SOURCES report different standard-route prices? Both stay listed; nothing is averaged."""
    by_source: Dict[str, set] = {}
    for p in prices:
        if p["source"] in ("openrouter", "artificial_analysis") and _comparable(p):
            by_source.setdefault(p["source"], set()).add((round(p["input_per_million"], 6), round(p["output_per_million"], 6)))
    sets = list(by_source.values())
    return len(sets) > 1 and not set.intersection(*sets)


def _aa_figures(observation: Dict[str, Any], seen_at: Any) -> tuple:
    benchmarks = [{"metric": k, "value": v, "source": "Artificial Analysis", "retrieved_at": _day(seen_at)}
                  for k, v in sorted((observation.get("evaluations") or {}).items()) if isinstance(v, (int, float)) and str(k).endswith("_index")]
    speeds = [{"metric": k, "value": v, "unit": "tokens per second" if k.endswith("tokens_per_second") else "seconds", "retrieved_at": _day(seen_at)}
              for k, v in sorted((observation.get("performance_v3") or {}).items()) if isinstance(v, (int, float))]
    old = (observation.get("performance") or {}).get(N.END_TO_END_SOURCE_KEY)
    if isinstance(old, (int, float)) and old > 0:
        speeds.append({"metric": N.END_TO_END_METRIC, "value": old, "unit": "seconds", "retrieved_at": _day(seen_at)})
    return benchmarks, speeds


def _run_cost(exact: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What AA reports it cost to run its Intelligence Index on this model. Not a price and not the cost of a user's request."""
    value = (exact[0]["observation"].get("artificial_analysis_intelligence_index_cost") or {}) if exact else {}
    total = value.get("total_cost") if isinstance(value, dict) else None
    return {"total_usd": total, "label": "AA's cost to run its Intelligence Index on this model (not a price or a request cost)"} if isinstance(total, (int, float)) else None


def _aa_price(row: Dict[str, Any], basis: Optional[str]) -> Optional[Dict[str, Any]]:
    p = row["observation"].get("pricing") or {}
    return _price("artificial_analysis", "Artificial Analysis reference", row["external_id"], p.get("price_1m_input_tokens"), p.get("price_1m_output_tokens"),
                  cache_read=p.get("price_1m_cache_hit_tokens"), cache_write=p.get("price_1m_cache_write_tokens"), raw=p or None, raw_unit="USD per million tokens",
                  retrieved_at=row["last_seen_at"], basis=basis)


def task_results(observations: List[Dict[str, Any]]) -> Dict[Optional[str], List[Dict[str, Any]]]:
    """canonical key (None = unmatched) -> benchmark results, with the same evidence decision ER-PCR's bridge uses (``epoch.assess``)."""
    out: Dict[Optional[str], List[Dict[str, Any]]] = {}
    for row, why in epoch.assess(observations):
        if row["observation"]["file"] not in epoch.BENCHMARKS:
            continue                                  # other benchmarks are listed separately (``epoch_results``), not as a task success rate
        o, spec = row["observation"], epoch.BENCHMARKS.get(row["observation"]["file"], {})
        value = None if o.get("score") is None or not o.get("scale") else round(o["score"] * o["scale"], 6)
        out.setdefault(row["canonical_key"], []).append({
            "scope": spec.get("scope", "other"), "value": value if value is not None and 0 <= value <= 1 else None, "use": "display_only",
            "display": f"{value * 100:.1f}%" if value is not None and 0 <= value <= 1 else "No valid score", "source": f"{o['benchmark']} ({epoch.ATTRIBUTION})", "url": spec.get("page"),
            "verified_at": _day(o.get("evaluated_at")), "setting": o.get("setting"), "sample_size": spec.get("items"), "model": o["model"], "organization": o.get("organization"),
            "note": f"not evidence because {why}" if why else BRIDGE_OFF})
    return out


BRIDGE_OFF = "not read by the router: the registry evidence bridge is switched off, or no offering has this exact model id"


def epoch_results(observations: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """canonical key -> EVERY Epoch result for the model, as published, with whether it is router evidence and why not."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for row, why in epoch.assess(observations):
        key, o = row["canonical_key"], row["observation"]
        if not key:
            continue
        if o.get("score") is not None and o.get("scale"):
            value = o["score"] * o["scale"]
            shown = f"{value * 100:.1f}%" if 0 <= value <= 1 else f"{o['score']:g}"
        else:                                          # no score column is named: the first numeric columns are shown under their own names
            numbers = [(k, v) for k, v in (o.get("columns") or {}).items() if k not in ("id", "UUID", "Rank") and _is_number(v)][:2]
            shown = "; ".join(f"{k}: {float(v):.4g}" for k, v in numbers) or "See the source columns"
        out.setdefault(key, []).append({
            "benchmark": o["benchmark"], "model_version": o["model_version"], "score": shown, "evaluated_at": _day(o.get("evaluated_at")), "run_by": o.get("run_by"),
            "configuration": o.get("configuration") or {}, "standard_error": o.get("stderr_as_published"), "log_url": o.get("log_url"), "source_reference": o.get("source_reference"),
            "superseded_by": o.get("superseded_by"), "task_type": epoch.BENCHMARKS.get(o["file"], {}).get("scope"),
            "evidence": why is None, "reason": None if why is None else why,
            "syndicated_from_aa": "artificialanalysis" in str(o.get("source_reference") or "").lower()})
    for rows in out.values():
        rows.sort(key=lambda r: (not r["evidence"], r["task_type"] is None, r["benchmark"].lower(), r["model_version"]))
    return out


def instruction_results(observations: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """LiveBench's instruction-following average: the one column in the archive that measures instruction following. Display only: its file states no score
    scale and no test date, and Epoch did not run it."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for o in observations:
        if o["source_id"] != epoch.SOURCE_ID or not o["canonical_key"] or o["observation"].get("file") != "live_bench_external.csv":
            continue
        data = o["observation"]
        value = (data.get("columns") or {}).get("IF Average")
        if value and _is_number(value):
            out.setdefault(o["canonical_key"], []).append({"value": float(value), "model_version": data["model_version"],
                                                           "version": data.get("configuration", {}).get("LiveBench Version"), "source": data.get("source_reference")})
    return out


def _is_number(v: Any) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def source_listings(observations: List[Dict[str, Any]], results: Dict[Optional[str], List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Display-only records for models another source names but the catalogue cannot identify, and for a gateway's own offerings."""
    def listing(key: str, name: str, developer: str, source: str, model_id: str, note: str, updated: Any, found: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {"key": key, "kind": "source_listing", "name": name, "developer": developer, "description": None, "model_ids": [{"provider": source, "id": model_id, "listed": False, "route_kind": "standard"}],
                "variants": [], "sources": [source], "corroborated": False, "aa_match": None, "match_status": "unmatched", "match_basis": note, "verification": "Unmatched",
                "publication": "unmatched", "lifecycle": None, "availability": "unknown", "deprecated": False, "expires_at": None, "context_window": None, "max_output_tokens": None,
                "input_modalities": [], "output_modalities": [], "supported_parameters": [], "capabilities": [], "prices": [], "price_conflict": False, "benchmarks": [], "speeds": [],
                "adapter_supported": False, "executable": False, "execution_verified": False, "routing_candidate": False, "released_at": None, "released_at_kind": None,
                "run_cost": None, "routing_note": "Not a catalogue model, so it cannot run here and is never recommended.", "updated_at": updated, "task_results": found}
    by_model: Dict[str, List[Dict[str, Any]]] = {}
    for r in results.get(None, []):                    # only the declared task benchmarks list unmatched models; the rest stay in the registry
        by_model.setdefault(r["model"], []).append(r)
    out = [listing(f"ep:{m}", m, str(rows[0]["organization"] or "Unknown developer"), epoch.SOURCE_ID, f"{epoch.SOURCE_ID}:{m}",
                   "No single catalogue model has this id and developer.", max((x["verified_at"] or "" for x in rows)) or None, rows) for m, rows in sorted(by_model.items())]
    return out + [listing(f"am:{o['external_id']}", o["name"], "APIMODELS gateway", apimodels.SOURCE_ID, f"{apimodels.GATEWAY}:{o['external_id']}", o["match_basis"],
                          _day(o["last_seen_at"]), []) for o in observations if o["source_id"] == apimodels.SOURCE_ID]


def build(models: Iterable[Any], offerings: Dict[str, Any], observations: List[Dict[str, Any]], *, routable: set, adapter_providers: set,
          configured: Callable[[str], bool], verified: Optional[set] = None) -> List[Dict[str, Any]]:
    """Pure. ``models``: catalogue views; ``offerings``: the catalogue's offering records; ``observations``: current source observations."""
    attached: Dict[str, List[Dict[str, Any]]] = {}
    loose: List[Dict[str, Any]] = []
    for o in observations:
        if o["source_id"] != "artificial_analysis":
            continue
        (attached.setdefault(o["canonical_key"], []) if o["canonical_key"] else loose).append(o)
    by_model: Dict[str, List[Any]] = {}
    for off in offerings.values():
        by_model.setdefault(off.canonical_key, []).append(off)

    verified = verified or set()                                  # (provider, model id) pairs with a successful run through AI Compass
    entries: List[Dict[str, Any]] = []
    for m in models:
        cat = m.catalog or {}
        key = cat.get("canonical_key")
        if not key:
            continue
        routes = sorted(by_model.get(key, []), key=lambda o: (o.provider, o.offering_model_id))
        listed = [o for o in routes if o.listed]
        sources = {SOURCE_NAMES[s] for s in cat.get("sources", []) if s in SOURCE_NAMES}
        prices, relayed = [], None
        for o in listed:
            pr, facts = o.pricing or {}, o.facts or {}
            shown = next((x for x in cat.get("offerings", []) if x["model_id"] == o.offering_model_id and x["provider"] == o.provider), {})
            label = f"{o.provider} price list" + ("" if o.source_id != "openrouter" else " (aggregator)")
            record = _price("openrouter" if o.source_id == "openrouter" else SOURCE_NAMES.get(o.source_id, o.source_id), label, o.offering_model_id,
                            pr.get("input_per_million"), pr.get("output_per_million"), cache_read=pr.get("cache_read_per_million"), cache_write=pr.get("cache_write_per_million"),
                            raw=facts.get("raw_pricing"), raw_unit=facts.get("raw_pricing_unit"), retrieved_at=shown.get("price_verified_at"), kind=_route_kind(o.offering_model_id))
            if record:
                prices.append(record)
            relayed = relayed or (facts.get("benchmarks") if o.source_id == "openrouter" else None)

        aa = attached.get(key, [])
        exact = [o for o in aa if o["match_status"] == "matched"]
        family = [o for o in aa if o["match_status"] == "family_price"]
        benchmarks, speeds = [], []
        if exact:
            sources.add("artificial_analysis")
            benchmarks, speeds = _aa_figures(exact[0]["observation"], exact[0]["last_seen_at"])
            found = _aa_price(exact[0], "listed for this model")
            prices += [found] if found else []
        elif family:
            sources.add("artificial_analysis")
            found = _aa_price(family[0], f"price identical on all {len(family)} reasoning settings listed; other figures are not joined")
            if found:
                found["route_id"] = None
                prices.append(found)
        if relayed:                         # a relay is the same AA observation: it adds only an index that was not received directly, never a second copy
            direct = {b["metric"] for b in benchmarks}
            benchmarks += [{"metric": f"artificial_analysis_{k}", "value": v, "source": "Artificial Analysis, relayed by OpenRouter", "retrieved_at": None}
                           for k, v in sorted(relayed.items()) if k.endswith("_index") and f"artificial_analysis_{k}" not in direct]

        expires = sorted(o.expires_at for o in listed if o.expires_at)
        deprecated = cat.get("lifecycle") == "deprecated" or cat.get("publication") == "retired" or bool(listed) and all(o.deprecated for o in listed)
        unavailable = cat.get("availability") == "unavailable" or (bool(routes) and not listed)
        adapter = [o for o in listed if o.provider.lower() in adapter_providers]
        runnable = bool(adapter) and any(configured(o.provider) for o in adapter) and not deprecated and not unavailable
        if cat.get("publication") != "published":
            candidate, why = False, "Not published in the catalogue" + (" (retired)." if cat.get("publication") == "retired" else ": not yet verified.")
        elif key not in routable:
            candidate, why = False, "No capability is verified for this model, so routing cannot recommend it."
        elif deprecated or unavailable:
            candidate, why = False, "Deprecated or unavailable."
        else:
            candidate, why = True, "Can be considered for requests that need one of its verified capabilities."
        stamps = [p["retrieved_at"] for p in prices if p["retrieved_at"]] + [b["retrieved_at"] for b in benchmarks if b["retrieved_at"]] + [_day(cat.get("last_changed_at"))]
        entries.append({
            "key": key, "kind": "catalogue", "name": m.model_name, "developer": m.developer or m.provider,
            "model_ids": [{"provider": o.provider, "id": o.offering_model_id, "listed": o.listed, "route_kind": _route_kind(o.offering_model_id)} for o in routes],
            "variants": list(cat.get("variants") or []), "description": m.description or None,
            "sources": sorted(sources), "corroborated": len(sources & EXTERNAL) >= 2,
            "aa_match": "exact" if exact else "price_only" if family else None,
            "match_status": "matched" if exact else "family_price" if family else "none",
            "match_basis": (exact[0]["match_basis"] if exact else family[0]["match_basis"] if family else None),
            "verification": VERIFICATION_LABEL.get(cat.get("verification_level"), "Unverified"), "publication": cat.get("publication"), "track": cat.get("track"),
            "lifecycle": cat.get("lifecycle"), "availability": "unavailable" if unavailable else cat.get("availability") or "unknown",
            "deprecated": bool(deprecated), "expires_at": _day(expires[0]) if expires else None,
            "context_window": m.context_window or None, "max_output_tokens": max((o.max_output_tokens or 0 for o in listed), default=0) or None,
            "input_modalities": list(m.modalities or []),
            "output_modalities": sorted({x for o in listed for x in (o.facts or {}).get("output_modalities", [])}) or ([m.modality] if m.modality else []),
            "supported_parameters": sorted({x for o in listed for x in (o.facts or {}).get("supported_parameters", [])}),
            "capabilities": list(m.capabilities or []), "prices": prices, "price_conflict": conflicting(prices), "benchmarks": benchmarks, "speeds": speeds,
            "adapter_supported": bool(adapter), "executable": runnable, "routing_candidate": candidate, "routing_note": why,
            "execution_verified": any((o.provider.lower(), o.offering_model_id) in verified for o in listed),
            "released_at": cat.get("released_at"), "released_at_kind": cat.get("released_at_kind"), "run_cost": _run_cost(exact),
            "updated_at": max((s for s in stamps if s), default=None)})

    for o in loose:
        benchmarks, speeds = _aa_figures(o["observation"], o["last_seen_at"])
        found = _aa_price(o, "listed for this Artificial Analysis entry")
        ambiguous = o["match_status"] == "ambiguous"
        entries.append({
            "key": f"aa:{o['external_id']}", "kind": "aa_listing", "name": o["name"], "developer": o["developer"] or "Unknown developer",
            "model_ids": [{"provider": "Artificial Analysis", "id": o["external_id"], "listed": True, "route_kind": "standard"}], "variants": [], "description": None,
            "sources": ["artificial_analysis"], "corroborated": False, "aa_match": None, "match_status": o["match_status"],
            "match_basis": o["match_basis"] or "No catalogue model has this identifier or exact name.",
            "verification": "Ambiguous match" if ambiguous else "Unmatched", "publication": "unmatched", "lifecycle": None, "availability": "unknown", "deprecated": False,
            "expires_at": None, "context_window": None, "max_output_tokens": None, "input_modalities": [], "output_modalities": [], "supported_parameters": [],
            "capabilities": [], "prices": [found] if found else [], "price_conflict": False, "benchmarks": benchmarks, "speeds": speeds,
            "adapter_supported": False, "executable": False, "execution_verified": False, "routing_candidate": False,
            "released_at": o["observation"].get("release_date"), "released_at_kind": "reported by Artificial Analysis", "run_cost": _run_cost([o]),
            "routing_note": "Not linked to a catalogue model, so it is not a routing candidate.",
            "updated_at": _day(o["last_seen_at"])})
    for o in observations:
        if o["source_id"] != "openrouter" or o["canonical_key"]:
            continue
        data = o["observation"]
        p = data.get("normalised_pricing") or {}
        found = _price("openrouter", "OpenRouter price list (aggregator)", o["external_id"], p.get("input_per_million"), p.get("output_per_million"),
                       cache_read=p.get("cache_read_per_million"), cache_write=p.get("cache_write_per_million"), raw=data.get("raw_pricing"),
                       raw_unit=data.get("raw_pricing_unit"), retrieved_at=o["last_seen_at"], kind=_route_kind(o["external_id"]))
        expires = data.get("expiration_date")
        entries.append({
            "key": f"or:{o['external_id']}", "kind": "or_listing", "name": o["name"], "developer": f"Namespace: {o['developer']}", "description": None,
            "model_ids": [{"provider": "OpenRouter", "id": o["external_id"], "listed": True, "route_kind": _route_kind(o["external_id"])}], "variants": [],
            "sources": ["openrouter"], "corroborated": False, "aa_match": None, "match_status": "unmatched", "match_basis": o["match_basis"],
            "verification": "Unregistered developer", "publication": "unmatched", "lifecycle": None, "availability": "unknown", "deprecated": False,
            "expires_at": _day(expires), "context_window": data.get("context_length"), "max_output_tokens": None,
            "input_modalities": data.get("input_modalities") or [], "output_modalities": data.get("output_modalities") or [], "supported_parameters": [], "capabilities": [],
            "prices": [found] if found else [], "price_conflict": False, "benchmarks": [], "speeds": [], "adapter_supported": False, "executable": False,
            "execution_verified": False, "released_at": None, "released_at_kind": None, "run_cost": None, "routing_candidate": False,
            "routing_note": "Its developer is not registered, so it is not a catalogue model and cannot be routed.", "updated_at": _day(o["last_seen_at"])})
    return entries


def _headline(entry: Dict[str, Any], field: str) -> Optional[float]:
    """The lowest standard-route price on record, for sorting only. None sorts last: unknown is never cheapest."""
    values = [p[field] for p in entry["prices"] if _comparable(p)]
    return min(values) if values else None


def query(entries: List[Dict[str, Any]], *, search: str = "", source: str = "all", status: str = "all", pricing: str = "all", sort: str = "name", page: int = 1,
          page_size: int = 12) -> Dict[str, Any]:
    catalogue = [e for e in entries if e["kind"] == "catalogue"]
    active = [e for e in catalogue if e["publication"] != "retired"]
    loose_kind = {"unmatched": "aa_listing", "unmatched_openrouter": "or_listing", "unmatched_research": "dataset_listing", "unmatched_sources": "source_listing"}.get(source)
    pool = [e for e in entries if e["kind"] == loose_kind] if loose_kind else (catalogue if status == "deprecated" else active)
    if source == "research":                 # includes retired models: most published research results are about models that have since been superseded
        pool = [e for e in catalogue if e.get("dataset_results")]
    if source in ("artificial_analysis", "openrouter", "curated"):
        pool = [e for e in pool if source in e["sources"]]
    elif source == "both":
        pool = [e for e in pool if {"artificial_analysis", "openrouter"} <= set(e["sources"])]
    tests = {"published": lambda e: e["publication"] == "published", "unverified": lambda e: e["publication"] != "published",
             "deprecated": lambda e: e["deprecated"] or e["availability"] == "unavailable", "executable": lambda e: e["executable"],
             "verified_execution": lambda e: e["execution_verified"], "routing": lambda e: e["routing_candidate"]}
    if status in tests:
        pool = [e for e in pool if tests[status](e)]
    if pricing in PRICING_FILTERS[1:]:
        pool = [e for e in pool if pricing in pricing_classes(e)]
    needle = search.strip().lower()
    if needle:
        pool = [e for e in pool if needle in e["name"].lower() or needle in str(e["developer"]).lower() or any(needle in i["id"].lower() for i in e["model_ids"])]
    names = lambda e: (str(e["developer"]).lower(), e["name"].lower(), e["key"])
    if sort in ("input", "output"):
        field = f"{sort}_per_million"
        pool = sorted(pool, key=lambda e: (_headline(e, field) is None, _headline(e, field) or 0.0, *names(e)))
    elif sort == "updated":
        pool = sorted(sorted(pool, key=names), key=lambda e: e["updated_at"] or "", reverse=True)
    else:
        pool = sorted(pool, key=names)
    start = (page - 1) * page_size
    return {"items": pool[start:start + page_size], "total": len(pool), "page": page, "page_size": page_size, "counts": counts(entries)}


def pricing_classes(entry: Dict[str, Any]) -> set:
    """Every class among this entry's offerings: a model can have a free and a paid offering, and they stay separate."""
    from app.services.model_metrics import pricing_class
    return {pricing_class(p["input_per_million"], p["output_per_million"], p["source"]) for p in entry["prices"]} or {"unknown"}


def counts(entries: List[Dict[str, Any]]) -> Dict[str, int]:
    catalogue = [e for e in entries if e["kind"] == "catalogue"]
    active = [e for e in catalogue if e["publication"] != "retired"]
    loose = [e for e in entries if e["kind"] == "aa_listing"]
    has = lambda e, s: s in e["sources"]
    return {"discovered": len(active), "retired": len(catalogue) - len(active), "published": sum(e["publication"] == "published" for e in active),
            "unverified": sum(e["publication"] != "published" for e in active), "openrouter": sum(has(e, "openrouter") for e in active),
            "artificial_analysis": sum(has(e, "artificial_analysis") for e in active), "both": sum(has(e, "openrouter") and has(e, "artificial_analysis") for e in active),
            "priced": sum(any(_comparable(p) for p in e["prices"]) for e in active), "price_conflicts": sum(e["price_conflict"] for e in active),
            "executable": sum(e["executable"] for e in active), "execution_verified": sum(e["execution_verified"] for e in active),
            "openrouter_unmatched": sum(e["kind"] == "or_listing" for e in entries),
            "research_models": sum(bool(e.get("dataset_results")) for e in catalogue), "pricing_free": sum("free" in pricing_classes(e) for e in active), "pricing_paid": sum("paid" in pricing_classes(e) for e in active),
            "pricing_unknown": sum("unknown" in pricing_classes(e) for e in active), "task_evidence": sum(bool(e.get("task_results")) for e in active),
            "sources_unmatched": sum(e["kind"] == "source_listing" for e in entries), "research_unmatched": sum(e["kind"] == "dataset_listing" for e in entries), "routing_candidates": sum(e["routing_candidate"] for e in active),
            "aa_unmatched": sum(e["match_status"] == "unmatched" for e in loose), "aa_ambiguous": sum(e["match_status"] == "ambiguous" for e in loose)}


def verified_execution() -> set:
    """(provider, model id) pairs that have actually run: a validated inference verification, or a successful request in the execution log. Read-only."""
    found: set = set()
    try:
        from app.services import model_registry_store
        with model_registry_store._conn() as c:
            for table, condition in (("current_inference_verifications", "status = 'validated'"), ("routing_execution_log", "outcome = 'success'")):
                if c.execute(f"SELECT to_regclass('public.{table}') AS t").fetchone()["t"] is not None:          # fixed names, never user input
                    found |= {(r["provider"].lower(), r["model_id"]) for r in c.execute(f"SELECT DISTINCT provider, model_id FROM {table} WHERE {condition}").fetchall()}
    except Exception as exc:                                       # unknown stays unverified
        logger.warning("execution proof unavailable: %s", type(exc).__name__)
    return found


def with_metrics(entries: List[Dict[str, Any]], shared: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    from app.services import model_metrics
    shared = shared if shared is not None else model_metrics.inputs([i["id"] for e in entries for i in e["model_ids"]])
    known: Dict[str, List[int]] = {}
    for e in entries:                                                  # context windows the catalogue DOES publish, by developer
        if e.get("context_window") and e.get("publication") in ("published", "unpublished") and model_metrics.is_chat_entry(e):
            known.setdefault(e["key"].split(":")[0], []).append(e["context_window"])
    allw = sorted(w for ws in known.values() for w in ws)
    pool = allw[len(allw) // 10] if len(allw) >= 10 else None
    for e in entries:
        slug = e["key"].split(":")[0]
        if not e.get("context_window") and e.get("publication") in ("published", "unpublished") and model_metrics.is_chat_entry(e) and len(known.get(slug, [])) >= 3:
            e["context_window_estimate"] = {"value": min(known[slug]), "basis": f"The lowest window published for the {len(known[slug])} other {slug} chat models in the catalogue is used."}
        elif not e.get("context_window") and e.get("publication") in ("published", "unpublished") and model_metrics.is_chat_entry(e) and pool:
            e["context_window_estimate"] = {"value": pool, "basis": f"The developer publishes too few windows, so the 10th percentile of all {len(allw)} windows the catalogue publishes for chat models is used."}
    for e in entries:
        e["metrics"] = model_metrics.for_api_model(e, **shared)
    return entries


def entry_from_model(m: Any) -> Dict[str, Any]:
    """The same entry shape from a catalogue view alone (when the full discovery view cannot be read): only what the view itself records."""
    cat = m.catalog or {}
    prices = []
    for o in cat.get("offerings", []):
        if not o.get("listed", True):
            continue
        source = "openrouter" if o.get("provider") == "OpenRouter" else "official_docs"
        found = _price(source, f"{o.get('provider')} price list", o.get("model_id"), o.get("input_per_million"), o.get("output_per_million"),
                       retrieved_at=o.get("price_verified_at"), kind=_route_kind(str(o.get("model_id"))))
        if found:
            prices.append(found)
    return {"model_ids": [{"id": o.get("model_id"), "provider": o.get("provider")} for o in cat.get("offerings", [])] or [{"id": m.model_id, "provider": m.provider}],
            "prices": prices, "benchmarks": [], "speeds": [], "context_window": m.context_window or None, "max_output_tokens": None, "aa_match": None}


def detail(entries: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
    return next((e for e in entries if e["key"] == key), None)


def source_status(state: Any, now: Optional[Any] = None) -> List[Dict[str, Any]]:
    """When each external source last succeeded and whether that is overdue. These are scheduled refreshes of published metadata, not live readings."""
    from datetime import datetime, timezone
    now = now or datetime.now(timezone.utc)
    out = []
    for source_id, label in (("openrouter", "OpenRouter"), ("artificial_analysis", "Artificial Analysis"), ("huggingface", "Hugging Face"), ("registry:epoch_ai", "Epoch AI")):
        s = state.sources.get(source_id)
        last = getattr(s, "last_success_at", None)
        age = None
        if last:
            try:
                age = (now - datetime.fromisoformat(str(last).replace("Z", "+00:00"))).total_seconds()
            except ValueError:
                age = None
        interval = max(getattr(s, "refresh_interval_minutes", 360) or 360, 1440) * 60          # the schedules run daily
        out.append({"source": source_id, "label": label, "last_success_at": last, "status": getattr(s, "status", "never_run") if s else "never_run",
                    "overdue": age is None or age > 2 * interval, "consecutive_failures": getattr(s, "consecutive_failures", 0) if s else 0})
    return out


class Unavailable(Exception):
    pass


def load() -> List[Dict[str, Any]]:
    """The current entries, cached. Raises Unavailable with a safe reason (never a connection string or upstream text)."""
    with _lock:
        if _cache["entries"] is not None and time.monotonic() - _cache["at"] < TTL_SECONDS:
            return _cache["entries"]
    from app.services import model_registry
    from app.services.catalog import registry as catalog_registry
    from app.services.routing_engine import registry_discovery
    if catalog_registry.origin() != "store":
        raise Unavailable("The persisted model registry is not available on this deployment.")
    observations: List[Dict[str, Any]] = []
    try:
        from app.services.model_intel.store import RegistryStore
        observations = RegistryStore().current_observations()
    except Exception as exc:
        logger.warning("source observations unavailable: %s", type(exc).__name__)
    routable: set = set()
    try:
        routable = {key for key, caps in registry_discovery.snapshot().capabilities.items()
                    if any(c["status"] == "supported" and c["verification"] in registry_discovery.CR.VERIFIED for c in caps.values())}
    except registry_discovery.RegistryDown:
        pass
    entries = build(catalog_registry.discovered_models(), catalog_registry.state().offerings, observations, routable=routable,
                    adapter_providers=set(catalog_registry.ADAPTER_PROVIDERS), configured=model_registry._configured, verified=verified_execution())
    entries = benchmark_evidence.annotate(entries)
    statuses: Dict[str, Dict[str, str]] = {}
    try:
        from app.services.model_intel.store import RegistryStore
        statuses = RegistryStore().capabilities_by_model()
    except Exception as exc:
        logger.warning("capability statuses unavailable: %s", type(exc).__name__)
    found = task_results(observations)
    everything, instructions = epoch_results(observations), instruction_results(observations)
    records = epoch_models.by_key(observations)
    for e in entries:
        if e["kind"] == "catalogue":
            e["task_results"], e["capability_status"] = found.get(e["key"], []), statuses.get(e["key"], {})
            e["epoch_results"], e["epoch_record"] = everything.get(e["key"], []), records.get(e["key"], [])
            e["instruction_results"] = instructions.get(e["key"], [])
    entries += source_listings(observations, found)
    with_metrics(entries)
    for e in entries:                                            # general indices, speeds and run costs stay in the registry; they are not model metrics
        for key in ("benchmarks", "speeds", "run_cost"):
            e.pop(key, None)
    with _lock:
        _cache.update(at=time.monotonic(), entries=entries)
    return entries
