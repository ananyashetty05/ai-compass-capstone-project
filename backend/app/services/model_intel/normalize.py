"""Pure functions: Artificial Analysis rows -> registry facts, and AA <-> catalogue matching. No I/O, no invention.

Only fields AA actually returned are emitted. A null stays null (AA: null means "not measured", never zero). Anything AA does not supply on the Free
shape (context window, modalities, licence, capabilities, languages) is NOT derived here; it must come from provider documentation or APIs.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

SOURCE_ID = "artificial_analysis"
CURRENCY = "USD"                                  # AA documents prices as USD per 1M tokens

# Metric identity. ``scale_*`` stay None until a live response confirms the scale: the bridge never converts a value whose scale is unknown.
# ``task_scopes`` is empty for general-purpose indices (they are not task-specific evidence).
EVAL_PREFIX = "artificial_analysis_"
PERF_V3_METRICS = {
    "mean_output_tokens_per_second": ("aa_output_tokens_per_second", "tokens/second", True),
    "mean_time_to_first_token_seconds": ("aa_time_to_first_token", "seconds", False),
    "mean_time_to_first_answer_token_seconds": ("aa_time_to_first_answer_token", "seconds", False),
}
# AA's end-to-end response time lives only in the older ``performance`` block (deprecated: AA documents it as null from 2026-12-10). It is AA's own figure for a
# standard request (10,000 input and 500 answer tokens, median across the providers serving the model).
END_TO_END_SOURCE_KEY = "median_end_to_end_response_time_seconds"
END_TO_END_METRIC = "aa_end_to_end_response_time"
END_TO_END_CONDITIONS = ("Published by Artificial Analysis for a standard request of 10,000 input and 500 answer tokens, as a median across the providers serving the model. "
                         "Its values match time to first answer token + 500 / output speed, so it is the source's estimate, not a timing of your request, provider or region.")
PRICE_FIELDS = {"price_1m_input_tokens": "input_price", "price_1m_output_tokens": "output_price",
                "price_1m_cache_hit_tokens": "cache_read_price", "price_1m_cache_write_tokens": "cache_write_price"}


@dataclass(frozen=True)
class MetricDef:
    metric_key: str
    metric_version: str
    name: str
    unit: Optional[str] = None
    scale_min: Optional[float] = None
    scale_max: Optional[float] = None
    higher_is_better: Optional[bool] = None
    task_scopes: tuple = ()
    source_id: str = SOURCE_ID
    description: Optional[str] = None


@dataclass
class BenchmarkFact:
    metric: MetricDef
    value: Optional[float]


@dataclass
class PriceFact:
    currency: str
    input_price: Optional[float]
    output_price: Optional[float]
    cache_read_price: Optional[float]
    cache_write_price: Optional[float]
    unit: str = "per_million_tokens"

    def hash(self) -> str:
        return hashlib.sha256(json.dumps([self.currency, self.unit, self.input_price, self.output_price, self.cache_read_price, self.cache_write_price]).encode()).hexdigest()


@dataclass
class AAModelFacts:
    external_id: str
    slug: Optional[str]
    name: str
    creator_id: str
    creator_name: Optional[str]
    openrouter_api_id: Optional[str]
    release_date: Optional[str]
    benchmarks: List[BenchmarkFact] = field(default_factory=list)
    price: Optional[PriceFact] = None
    raw_hash: str = ""


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _nonneg(v: Any) -> Optional[float]:
    f = _num(v)
    return f if f is not None and f >= 0 else None


def _text(v: Any, limit: int = 200) -> Optional[str]:
    return v.strip()[:limit] if isinstance(v, str) and v.strip() else None


def _metric_name(key: str) -> str:
    return key.replace("_", " ").strip().title()


def extract(row: Dict[str, Any], index_version: Any = None) -> AAModelFacts:
    """One validated AA row -> facts. Unknown/missing/invalid numbers are skipped, not defaulted."""
    cr = row["model_creator"]
    ver = "" if index_version in (None, "") else str(index_version)
    facts = AAModelFacts(external_id=row["id"], slug=_text(row.get("slug")), name=row["name"].strip(), creator_id=cr["id"], creator_name=_text(cr.get("name")),
                         openrouter_api_id=_text(row.get("openrouter_api_id")), release_date=_text(row.get("release_date"), 40),
                         raw_hash=hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest())
    ev = row.get("evaluations")
    if isinstance(ev, dict):
        for key, val in sorted(ev.items()):
            v = _num(val)
            if v is None or not (key.startswith(EVAL_PREFIX) and key.endswith("_index")):
                continue                                         # only headline indices are interpreted; per-benchmark detail is not on the Free shape
            facts.benchmarks.append(BenchmarkFact(MetricDef(key, ver, _metric_name(key[len(EVAL_PREFIX):]), higher_is_better=None,    # AA's pages state no direction
                                                            description="Artificial Analysis headline index; scale and per-task relevance not yet verified"), v))
    p3 = row.get("performance_v3")
    if isinstance(p3, dict):
        for src_key, (mkey, unit, hib) in PERF_V3_METRICS.items():
            v = _nonneg(p3.get(src_key))
            if v is not None:
                facts.benchmarks.append(BenchmarkFact(MetricDef(mkey, "", _metric_name(mkey), unit=unit, higher_is_better=hib,
                                                                description="Artificial Analysis Performance v3 mean (500 answer tokens)"), v))
    old = row.get("performance")
    if isinstance(old, dict):
        v = _num(old.get(END_TO_END_SOURCE_KEY))
        if v is not None and v > 0:                              # zero or negative is not a response time
            facts.benchmarks.append(BenchmarkFact(MetricDef(END_TO_END_METRIC, "", "Aa End To End Response Time", unit="seconds", higher_is_better=False,
                                                            description=END_TO_END_CONDITIONS), v))
    pr = row.get("pricing")
    if isinstance(pr, dict):
        vals = {dst: _nonneg(pr.get(src)) for src, dst in PRICE_FIELDS.items()}
        if any(v is not None for v in vals.values()):
            facts.price = PriceFact(CURRENCY, vals["input_price"], vals["output_price"], vals["cache_read_price"], vals["cache_write_price"])
    return facts


# ── matching AA models to the existing catalogue ────────────────────────────────
@dataclass
class CatalogEntry:
    canonical_key: str
    developer_slug: Optional[str]
    name: str
    offering_ids: tuple = ()


@dataclass
class Match:
    status: str                         # matched | candidate
    canonical_key: Optional[str] = None
    basis: Optional[str] = None


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower().replace("+", "plus"))      # '+' names a different model (Command A+ is not Command A)


MATCHER_VERSION = "m4"              # bump when matching rules change, so unchanged source data is re-matched on the next sync

# Creator names Artificial Analysis uses that the catalogue's developer aliases do not list. Identity of an organisation only; a model still has to match.
CREATOR_ALIASES = {"zai": "zhipu", "kimi": "moonshot", "spacexai": "xai"}


def _bare_name(name: str) -> str:
    return re.sub(r"^[A-Za-z0-9 .\-]{2,24}:\s+", "", name)                 # aggregator listings write "Developer: Model"


def _id_tails(e: CatalogEntry) -> set:
    return {norm_name(o.split("/", 1)[-1]) for o in e.offering_ids if ":" not in o}      # ':batch' / ':free' are different endpoints


def _tokens(s: str) -> frozenset:
    return frozenset(re.findall(r"[a-z]+|\d+", s.lower()))


def match(facts: AAModelFacts, catalog: Iterable[CatalogEntry], creator_to_slug: Dict[str, str]) -> Match:
    """Attached automatically only on an exact identifier, or an exact name within the same developer, and only if unique.
    Anything weaker is a SUGGESTION kept on the unattached candidate for human review: variant qualifiers ('(high)') and re-ordered words are never attached."""
    entries = list(catalog)
    if facts.openrouter_api_id:
        hits = [e for e in entries if facts.openrouter_api_id in e.offering_ids]
        if len({e.canonical_key for e in hits}) == 1:
            return Match("matched", hits[0].canonical_key, "openrouter_api_id")
    creator = norm_name(facts.creator_name or "")
    slug = creator_to_slug.get(creator) or CREATOR_ALIASES.get(creator)
    if not slug:
        return Match("candidate")
    own = [e for e in entries if e.developer_slug == slug]
    unique = lambda hits: hits[0].canonical_key if len({e.canonical_key for e in hits}) == 1 else None
    hit = unique([e for e in own if norm_name(facts.name) in (norm_name(e.name), norm_name(_bare_name(e.name)))])
    if hit:
        return Match("matched", hit, "developer+normalised_name")
    qualified = "(" in facts.name
    if facts.slug and not qualified:
        hit = unique([e for e in own if norm_name(facts.slug) in _id_tails(e)])
        if hit:             # one catalogue record can group several releases (base / instruct, dated snapshots), so an id hit is not proof of identity
            return Match("candidate", basis=f"suggested: {hit} (a model id equals the source slug; confirm the release and variant)")
    base = re.sub(r"\s*\([^)]*\)", "", facts.name).strip()
    if qualified:
        hit = unique([e for e in own if norm_name(_bare_name(e.name)) == norm_name(base)])
        if hit:
            return Match("candidate", basis=f"suggested: {hit} (variant of this model)")
    hit = unique([e for e in own if _tokens(_bare_name(e.name)) == _tokens(base)])
    if hit:
        return Match("candidate", basis=f"suggested: {hit} (same words, different order or punctuation)")
    return Match("candidate")


# ── family prices ───────────────────────────────────────────────────────────────
# Settings of one model, as Artificial Analysis writes them in parentheses. They change how hard a model works, not which model it is. Anything else in
# parentheses (a date, a context size, a base model, a quantisation) may name a different release, so a family containing it is never joined.
EFFORT_QUALIFIERS = frozenset({"minimal", "low", "medium", "high", "xhigh", "max", "reasoning", "non-reasoning", "default fallback"})
FAMILY_PRICE_BASIS = "price identical on every listed reasoning setting of this model"


@dataclass(frozen=True)
class FamilyPrice:
    price: PriceFact
    variants: tuple                     # the source's variant names that all carry exactly this price


def _base_name(name: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", name).strip()


def _effort_only(name: str) -> bool:
    return all(part.strip().lower() in EFFORT_QUALIFIERS for group in re.findall(r"\(([^)]*)\)", name) for part in group.split(",")) and name.count("(") == name.count(")")


def family_prices(facts: Iterable[AAModelFacts], catalog: Iterable[CatalogEntry], creator_to_slug: Dict[str, str], matches: Dict[str, Match]) -> Dict[str, FamilyPrice]:
    """PRICE ONLY, for a model the source lists once per reasoning setting. A price is attached to a catalogue model when
      * the base name equals exactly one catalogue record of the same developer (two records with that name = ambiguous, nothing is attached),
      * every row of that base name carries only reasoning-setting qualifiers,
      * every row has both unit prices, they are identical across rows, and they are not both zero,
      * no row is already matched to that record (its own price is used then).
    No variant is chosen, so nothing is guessed. Benchmarks and speed differ between settings and are never joined this way."""
    entries = list(catalog)
    groups: Dict[tuple, List[AAModelFacts]] = {}
    for f in facts:
        creator = norm_name(f.creator_name or "")
        slug = creator_to_slug.get(creator) or CREATOR_ALIASES.get(creator)
        if slug:
            groups.setdefault((slug, norm_name(_base_name(f.name))), []).append(f)
    already = {m.canonical_key for m in matches.values() if m.canonical_key}
    out: Dict[str, FamilyPrice] = {}
    claimed: Dict[str, int] = {}
    for (slug, base), rows in sorted(groups.items()):
        if not any("(" in r.name for r in rows) or not all(_effort_only(r.name) for r in rows):
            continue
        keys = {e.canonical_key for e in entries if e.developer_slug == slug and norm_name(_bare_name(e.name)) == base}
        if len(keys) != 1:
            continue
        key = next(iter(keys))
        if key in already or any(r.price is None or r.price.input_price is None or r.price.output_price is None for r in rows):
            continue
        pairs = {(r.price.currency, r.price.unit, r.price.input_price, r.price.output_price) for r in rows}
        if len(pairs) != 1:
            continue
        currency, unit, inp, outp = next(iter(pairs))
        if inp == 0 and outp == 0:
            continue
        same = lambda attr: (lambda values: next(iter(values)) if len(values) == 1 else None)({getattr(r.price, attr) for r in rows})
        claimed[key] = claimed.get(key, 0) + 1
        out[key] = FamilyPrice(PriceFact(currency, inp, outp, same("cache_read_price"), same("cache_write_price"), unit), tuple(sorted(r.name for r in rows)))
    return {k: v for k, v in out.items() if claimed[k] == 1}


def match_all(facts: Iterable[AAModelFacts], catalog: Iterable[CatalogEntry], creator_to_slug: Dict[str, str]) -> Dict[str, Match]:
    """``match`` for a whole snapshot. If several AA rows (e.g. reasoning-effort variants) land on one catalogue model, none is attached:
    merging them would mix the benchmarks and prices of different variants, and picking one would be a guess."""
    entries = list(catalog)
    out = {f.external_id: match(f, entries, creator_to_slug) for f in facts}
    claims: Dict[str, int] = {}
    for m in out.values():
        if m.canonical_key:
            claims[m.canonical_key] = claims.get(m.canonical_key, 0) + 1
    return {k: Match("candidate", basis=f"ambiguous: {claims[m.canonical_key]} source variants for {m.canonical_key}")
            if m.canonical_key and claims[m.canonical_key] > 1 else m for k, m in out.items()}
