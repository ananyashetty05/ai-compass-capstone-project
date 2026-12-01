"""Populates and reads the capability / language registry.

Three sources, kept apart (one row per model x capability x source):
  <developer>_official_docs  provider_documented      verified page evidence (official_docs.py)
  catalog_metadata           third_party_reported     declared modalities / capability flags already in the catalogue (aggregator or repository metadata)
  artificial_analysis        independently_benchmarked only a capability-specific AA index counts; a general index proves no capability

Only VERIFIED levels (see VERIFIED) can satisfy a mandatory routing requirement. Everything else is stored and visible but never grants eligibility.
Languages are recorded per capability and direction and are never inherited from another capability.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from app.services.catalog.state import AUTH_OFFICIAL, CatalogState, Event, Observation, iso
from app.services.model_intel import languages as L
from app.services.model_intel import official_docs as O
from app.services.model_intel.vocab import CAPABILITIES

PROVIDER_DOCUMENTED, INTERNALLY_TESTED, BENCHMARKED, THIRD_PARTY, UNKNOWN, DISPUTED = (
    "provider_documented", "internally_tested", "independently_benchmarked", "third_party_reported", "unknown", "disputed")
RANK = {INTERNALLY_TESTED: 0, PROVIDER_DOCUMENTED: 1, BENCHMARKED: 2, THIRD_PARTY: 3, UNKNOWN: 4}
VERIFIED = {PROVIDER_DOCUMENTED, INTERNALLY_TESTED, BENCHMARKED}
LANGUAGE_VERIFIED = {PROVIDER_DOCUMENTED, INTERNALLY_TESTED}

# Capability-specific AA indices only.
AA_CAPABILITY_METRICS = {"artificial_analysis_coding_index": "coding"}


@dataclass(frozen=True)
class CapRow:
    canonical_key: str
    capability: str
    source_id: str
    status: str
    verification: str
    input_modalities: Tuple[str, ...] = ()
    output_modalities: Tuple[str, ...] = ()


# ── resolution (pure) ────────────────────────────────────────────────────────
def resolve(cap_rows: Iterable[Dict[str, Any]], lang_rows: Iterable[Dict[str, Any]] = ()) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """-> {canonical_key: {capability: {status, verification, sources, input_modalities, output_modalities, languages{direction: {tag}}, evidence[]}}}.
    supported + unsupported from different sources -> status/verification 'disputed' (never silently resolved)."""
    grouped: Dict[Tuple[str, str], list] = {}
    for r in cap_rows:
        grouped.setdefault((r["canonical_key"], r["capability_key"]), []).append(r)
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for (ck, cap), rows in grouped.items():
        states = {r["status"] for r in rows}
        yes = [r for r in rows if r["status"] == "supported"]
        if yes and "unsupported" in states:
            status, verification = DISPUTED, DISPUTED
        elif yes:
            status, verification = "supported", min((r["verification"] for r in yes), key=lambda v: RANK.get(v, 9))
        else:
            status = "unsupported" if "unsupported" in states else "unknown"
            verification = UNKNOWN
        out.setdefault(ck, {})[cap] = {
            "status": status, "verification": verification, "sources": sorted(r["source_id"] for r in rows),
            "input_modalities": sorted({m for r in yes for m in (r.get("input_modalities") or [])}),
            "output_modalities": sorted({m for r in yes for m in (r.get("output_modalities") or [])}),
            "languages": {"input": {}, "output": {}},
            # a pair restriction applies only when every verified supporting source states one
            "pivot_language": (lambda strong: strong[0] if strong and all(strong) else None)([r.get("pivot_language") for r in yes if r["verification"] in VERIFIED]),
            "evidence": [{"source_id": r["source_id"], "status": r["status"], "verification": r["verification"], "url": r.get("url"),
                          "retrieved_at": str(r["retrieved_at"]) if r.get("retrieved_at") else None, "quote": r.get("note")} for r in rows]}
    for r in lang_rows:
        cap = out.get(r["canonical_key"], {}).get(r["capability_key"])
        if not cap:
            continue
        slot = cap["languages"][r["direction"]]
        tag = r["language_tag"]
        if tag not in slot or RANK.get(r["verification"], 9) < RANK.get(slot[tag]["verification"], 9):
            slot[tag] = {"verification": r["verification"], "source_id": r["source_id"], "url": r.get("url")}
    return out


def catalog_metadata_claims(state: CatalogState) -> List[CapRow]:
    """Capabilities that follow DIRECTLY from what the catalogue already records. Audio output alone is not 'text-to-speech' and audio input alone is not
    'speech-to-text': those need a source that says so."""
    out: List[CapRow] = []
    explicit = {"reasoning", "coding", "tool_calling", "structured_output", "file_input", "audio_input", "image_understanding", "embedding", "image-generation"}
    for key, m in state.models.items():
        if m.publication != "published" or set(m.sources or []) == {O.SOURCE_ID}:
            continue                                                       # a documentation-only record already carries its claims at the documented level
        i, o = set(m.input_modalities or []), set(m.output_modalities or [])
        found: Dict[str, Tuple[tuple, tuple]] = {}
        if "text" in i and "text" in o:
            found["text-generation"] = (("text",), ("text",))
        if "image" in i and "text" in o:
            found["image_understanding"] = (("image",), ("text",))
        if "video" in i and "text" in o:
            found["video-understanding"] = (("video",), ("text",))
        if "embeddings" in o:
            found["embedding"] = (tuple(sorted(i)), ("embeddings",))
        if "image" in o:
            found["image-generation"] = (tuple(sorted(i)), ("image",))
        if "video" in o:
            found["video-generation"] = (tuple(sorted(i)), ("video",))
        for c in m.capabilities or []:
            if c in explicit and c in CAPABILITIES:
                found.setdefault(c, ((), ()))
        out += [CapRow(key, c, "catalog_metadata", "supported", THIRD_PARTY, mi, mo) for c, (mi, mo) in sorted(found.items())]
    return out


# ── registering documented models in the existing catalogue (additive) ────────
def _variant_free(model_id: str) -> str:
    return model_id.split("/", 1)[-1]


def find_existing(state: CatalogState, developer: str, model_id: str) -> Optional[str]:
    """Canonical key of the catalogue model that already offers exactly this developer model id (':batch' / ':free' routes are different ids)."""
    hits = {o.canonical_key for o in state.offerings.values()
            if _variant_free(o.offering_model_id).lower() == model_id.lower() and (state.models.get(o.canonical_key) and state.models[o.canonical_key].developer == developer)}
    if len(hits) == 1:
        return hits.pop()
    from app.services.catalog.versions import classify
    slug = classify(model_id, model_id, developer).canonical_slug
    key = f"{developer}:{slug}"
    existing = state.models.get(key)
    if existing and any(_variant_free(o.offering_model_id).lower() == model_id.lower() for o in state.offerings.values() if o.canonical_key == key):
        return key
    return None


def register_documented_models(state: CatalogState, models: List[O.DocModel], now: datetime) -> Tuple[Dict[str, str], List[Event], List[str]]:
    """Adds catalogue records ONLY for documented models that have none. Existing records are never rewritten (an official offering row is added if missing),
    and retention is not run, so nothing existing is superseded or retired. -> ({developer/model_id: canonical_key}, events, new keys)."""
    from app.services.catalog import engine, merge as merge_mod
    from app.services.catalog.state import LineageRecord, OfferingRecord, R_UNMANAGED
    for slug, rec in engine.registered_developers().items():
        state.developers.setdefault(slug, rec)
    keys: Dict[str, str] = {}
    events: List[Event] = []
    created: List[str] = []
    ts = iso(now)
    for dm in models:
        ident = f"{dm.developer}/{dm.model_id}"
        url = dm.claims[0].url
        urls = ({"kind": "documentation", "url": url, "label": "Official documentation"},)
        existing = find_existing(state, dm.developer, dm.model_id)
        if existing is None:
            before = set(state.models)
            obs = Observation(source_id=O.SOURCE_ID, authority=AUTH_OFFICIAL, offering_provider=dm.provider, offering_model_id=dm.model_id, name=dm.name,
                              developer=dm.developer, capabilities=tuple(sorted({c.capability for c in dm.claims})),
                              input_modalities=tuple(sorted({m for c in dm.claims for m in c.input_modalities})),
                              output_modalities=tuple(sorted({m for c in dm.claims for m in c.output_modalities})),
                              urls=urls, expires_at=dm.expires_at, deprecated=dm.deprecated)
            staged = CatalogState(developers=state.developers)                # merge in isolation: it cannot touch an existing record
            ev = merge_mod.merge_observations(staged, [obs], now)
            key, rec = next(iter(staged.models.items()))
            if key in before:                                                   # same canonical slug as a different model id: keep both distinct
                key = f"{dm.developer}:{dm.model_id.lower()}"
                if key in state.models:
                    keys[ident] = key
                    continue
                rec.canonical_key = key
            # No generation is claimed for a documentation-registered record, so lineage retention can never retire anything on its account.
            rec.generation_key, rec.generation_kind, rec.generation_label, rec.generation_sort = None, "none", None, []
            rec.retention, rec.retention_reason = R_UNMANAGED, "registered from official documentation"
            state.lineages.setdefault(rec.lineage_key, LineageRecord(rec.lineage_key, rec.developer, rec.family, rec.track))
            rec.publication, rec.published_at = "published", ts
            rec.availability, rec.lifecycle = ("deprecated" if dm.deprecated else "public"), ("deprecated" if dm.deprecated else "active")
            state.models[key] = rec
            off = next(iter(staged.offerings.values()))
            off.canonical_key, off.offering_key = key, f"{key}|{dm.provider}|{dm.model_id}"
            state.offerings[off.offering_key] = off
            events += [Event(e.event_type, e.entity_type, key if e.entity_type == "model" else off.offering_key, ts, e.from_state, e.to_state, e.reason) for e in ev]
            events.append(Event("model_published", "model", key, ts, "unpublished", "published", "official documentation"))
            created.append(key)
        else:
            key = existing
            okey = f"{key}|{dm.provider}|{dm.model_id}"
            if okey not in state.offerings:
                state.offerings[okey] = OfferingRecord(offering_key=okey, canonical_key=key, provider=dm.provider, offering_model_id=dm.model_id, source_id=O.SOURCE_ID,
                                                       authority=AUTH_OFFICIAL, urls=[dict(u) for u in urls], expires_at=dm.expires_at, deprecated=dm.deprecated, first_seen_at=ts)
                events.append(Event("offering_discovered", "offering", okey, ts, to_state="listed", reason="official documentation"))
        keys[ident] = key
    return keys, events, created


PRICE_RECHECK_DAYS = 7


def apply_documented_prices(state: CatalogState, models: List[O.DocModel], keys: Dict[str, str], now: datetime) -> List[Event]:
    """Each official price goes on that provider's own offering and nowhere else. Written when it changed, or to renew its date about once a week."""
    events: List[Event] = []
    for dm in models:
        off = state.offerings.get(f"{keys.get(f'{dm.developer}/{dm.model_id}')}|{dm.provider}|{dm.model_id}")
        if off is None or dm.price is None or off.source_id != O.SOURCE_ID:
            continue
        value = lambda p: {k: v for k, v in (p or {}).items() if k != "verified_at"}
        old = off.pricing or {}
        age = (now.date() - date.fromisoformat(old["verified_at"])).days if old.get("verified_at") else None
        if value(old) == value(dm.price) and age is not None and age < PRICE_RECHECK_DAYS:
            continue
        money = lambda p: f"{p['input_per_million']:g}/{p['output_per_million']:g} USD per 1M" if p.get("input_per_million") is not None else None
        events.append(Event("offering_changed", "offering", off.offering_key, iso(now), money(old), money(dm.price), "list price read from official documentation"))
        off.pricing = dict(dm.price)
    return events


def ingest_official_docs(catalog_store, registry_store, *, fetch=O.fetch_page, manifest=None, now: Optional[datetime] = None) -> Dict[str, Any]:
    from app.services.catalog.engine import RefreshReport
    import uuid
    now = now or datetime.now(timezone.utc)
    models, pages, problems = O.collect(manifest, fetch, now.date())
    if not models:
        return {"source": O.SOURCE_ID, "status": "failed", "problems": problems}
    state = catalog_store.load()
    version = state.version
    keys, events, created = register_documented_models(state, models, now)
    priced = apply_documented_prices(state, models, keys, now)
    events += priced
    if events:
        run_id = uuid.uuid4().hex[:16]
        for e in events:
            e.run_id = run_id
        state.version, state.published_at = version + 1, iso(now)
        report = RefreshReport(run_id=run_id, trigger="official_docs", started_at=iso(now), finished_at=iso(now), published=True, version=state.version,
                               counts={"events": len(events), "new_models": len(created)})
        if not catalog_store.commit(state, events, report, expected_version=version, bump=True):
            return {"source": O.SOURCE_ID, "status": "conflict", "problems": problems}
    registry_store.ensure_vocabulary()
    evidence: Dict[str, int] = {}

    def ev(page: str, developer: str) -> int:
        if page not in evidence:
            evidence[page] = registry_store.evidence_for(source_id=f"{developer}_official_docs", source_kind="official_doc", url=pages[page]["url"], content_hash=pages[page]["hash"])
        return evidence[page]

    caps, langs, reasserted = [], [], {}
    for dm in models:
        key = keys.get(f"{dm.developer}/{dm.model_id}")
        if not key:
            continue
        source = f"{dm.developer}_official_docs"
        for c in dm.claims:
            eid = ev(c.page, dm.developer)
            caps.append((key, c.capability, source, "supported", PROVIDER_DOCUMENTED, list(c.input_modalities), list(c.output_modalities), eid, c.pivot_language))
            lang_page = next((p for p, m in pages.items() if m["url"] == c.language_url), c.page)
            for tag, direction in c.languages:
                langs.append((key, c.capability, tag, direction, source, PROVIDER_DOCUMENTED, ev(lang_page, dm.developer)))
            reasserted.setdefault((key, source), set()).add(c.capability)
    written = registry_store.upsert_capabilities(caps)
    lang_written = registry_store.upsert_capability_languages(langs)
    failed_pages = {p["page"] for p in problems if "page" in p}
    retracted = 0 if failed_pages or [p for p in problems if "price" not in p] else registry_store.retract_unasserted(reasserted)
    return {"source": O.SOURCE_ID, "status": "ok" if not problems else "partial", "documented_models": len(models), "new_catalogue_models": len(created), "prices_read": sum(m.price is not None for m in models), "prices_written": len(priced),
            "capability_claims": len(caps), "capability_rows_changed": written, "language_claims": len(langs), "language_rows_changed": lang_written,
            "capabilities_retracted_to_unknown": retracted, "problems": problems}


def ingest_catalog_metadata(catalog_store, registry_store) -> Dict[str, Any]:
    rows = catalog_metadata_claims(catalog_store.load())
    registry_store.ensure_vocabulary()
    eid = registry_store.evidence_for(source_id="catalog_metadata", source_kind="api", url=None, content_hash=None,
                                      note="derived from catalog_models modalities/capability flags (aggregator or repository metadata)")
    changed = registry_store.upsert_capabilities([(r.canonical_key, r.capability, r.source_id, r.status, r.verification,
                                                   list(r.input_modalities), list(r.output_modalities), eid, None) for r in rows])
    return {"source": "catalog_metadata", "status": "ok", "claims": len(rows), "rows_changed": changed}


def ingest_benchmarked_capabilities(registry_store) -> Dict[str, Any]:
    rows = [b for b in registry_store.current_benchmarks() if b["metric_key"] in AA_CAPABILITY_METRICS and b.get("value") is not None]
    if not rows:
        return {"source": "artificial_analysis", "status": "ok", "claims": 0, "rows_changed": 0}
    registry_store.ensure_vocabulary()
    eid = registry_store.evidence_for(source_id="artificial_analysis", source_kind="api", url="https://artificialanalysis.ai", content_hash=None,
                                      note="capability-specific index measured")
    changed = registry_store.upsert_capabilities([(b["canonical_key"], AA_CAPABILITY_METRICS[b["metric_key"]], "artificial_analysis", "supported", BENCHMARKED, [], [], eid, None)
                                                  for b in rows])
    return {"source": "artificial_analysis", "status": "ok", "claims": len(rows), "rows_changed": changed}
