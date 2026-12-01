"""APIMODELS 30-day success rates, imported from a supplied, dated Markdown snapshot. Nothing is fetched here and nothing is scraped.

What the figure is: a success rate measured THROUGH THE APIMODELS GATEWAY over a 30-day window. It is not the model's own reliability, not the developer's uptime,
not an answer-correctness score, and not a measurement of any other provider's offering of the same model.

What is known about this snapshot, and what is not: the owner copied the table by hand and gave the capture date. The exact reporting period and the
number of calls behind each rate were not supplied, so both are stored as unknown, never invented.

Identity: a row matches a catalogue model only on an EXACT name (after removing case, spaces and punctuation, and a leading "Developer:" prefix) or an
exact provider model id. More than one catalogue model with that name is ambiguous and nothing is attached. No fuzzy matching and no alias table is used.

Evidence for ER-PCR: a matched row becomes one reliability EvidenceRecord (documented by an identifiable source, dated, kind "telemetry") for each of the model's
own provider ids whose name equals the matched name, never for ``:batch``, ``:free`` or other variant ids. ER-PCR's own tiers, freshness windows and rival
rules decide what it can change; none of them is touched here.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.model_intel.normalize import norm_name
from app.services.model_intel.observations import _row
from app.services.routing_engine.evidence import T2, EvidenceRecord

SOURCE_ID = "apimodels_snapshot"
ATTRIBUTION = "APIMODELS"
URL = "https://apimodels.app/reliability"
GATEWAY = "apimodels"
WINDOW_DAYS = 30
PROVENANCE = "manually supplied snapshot (not a live feed, not scraped)"
METHOD = "published APIMODELS 30-day success rate through the APIMODELS gateway"
LIMITS = ("Measured through the APIMODELS gateway only, over a 30-day window whose exact dates were not supplied. The number of calls behind it is not known. "
          "It is not the model's own reliability, not the developer's uptime and not answer correctness, and it says nothing about other providers' offerings.")
CATEGORIES = {"image": "Image models", "video": "Video models", "language": "Language models", "audio": "Audio models", "embedding": "Embedding models"}
_HEADING = re.compile(r"^#{2,3}\s*(?:\d+\.\s*)?(image|video|language|audio|embedding)\s+models?\s*$", re.I)
_ROW = re.compile(r"^\|\s*(.+?)\s*\|\s*(\d{1,3}(?:\.\d+)?)\s*%\s*\|\s*$")
_DATE = re.compile(r"snapshot captured:?\**\s*(20\d\d-\d\d-\d\d)", re.I)


class SnapshotError(Exception):
    """``str`` is a short safe kind."""


def parse(text: str, source_file: str = "") -> Tuple[str, List[Dict[str, Any]]]:
    """(snapshot date, rows exactly as supplied). Only the data tables before any "Part B" instructions are read."""
    text = re.split(r"^#\s*Part B\b", text, maxsplit=1, flags=re.M | re.I)[0]
    found = _DATE.search(text)
    if not found:
        raise SnapshotError("no_snapshot_date")
    rows, category, seen = [], None, set()
    for line in text.splitlines():
        h = _HEADING.match(line.strip())
        if h:
            category = h[1].lower()
            continue
        m = _ROW.match(line.strip())
        if m and category:
            name, percent = m[1], float(m[2])
            if not 0 <= percent <= 100:
                raise SnapshotError("value_out_of_range")
            if (category, name) in seen:
                raise SnapshotError("duplicate_row")
            seen.add((category, name))
            rows.append({"name": name, "category": category, "success_percent": percent, "snapshot_date": found[1], "source_file": source_file})
    if not rows:
        raise SnapshotError("no_rows")
    return found[1], rows


def read_file(path: Path) -> Tuple[str, List[Dict[str, Any]]]:
    try:
        return parse(Path(path).read_text(encoding="utf-8"), Path(path).name)
    except (OSError, UnicodeDecodeError) as exc:
        raise SnapshotError("unreadable") from exc


def _plain(name: str) -> str:
    return norm_name(re.sub(r"^[^:]{2,30}:\s+", "", name))


def _tail(offering_id: str) -> str:
    return norm_name(offering_id.split("/", 1)[1] if offering_id.count("/") == 1 else offering_id)


def observations(rows: List[Dict[str, Any]], catalog: Iterable[Any]) -> List[Dict[str, Any]]:
    entries = list(catalog)
    by_name: Dict[str, set] = {}
    by_id: Dict[str, set] = {}
    for e in entries:
        by_name.setdefault(_plain(e.name), set()).add(e.canonical_key)
        for oid in e.offering_ids:
            if ":" not in oid:
                by_id.setdefault(_tail(oid), set()).add(e.canonical_key)
    developer_of = {e.canonical_key: e.developer_slug for e in entries}
    plain_of = {e.canonical_key: _plain(e.name) for e in entries}
    out = []
    for r in rows:
        want = norm_name(r["name"])
        named, ided = by_name.get(want, set()), by_id.get(want, set())
        found = named | ided
        also: List[str] = []
        if len(found) > 1 and len({developer_of[k] for k in found}) == 1 and all(plain_of[k] == want or k in ided for k in found):
            key, status = sorted(found)[0], "matched"                              # several catalogue records of ONE developer, all with exactly this name: one model
            also = sorted(found)[1:]
            basis = f"exact_name: {len(found)} catalogue records of the same developer have exactly this name, so they are one model listed twice; the figure applies to each record's own ids"
        elif len(found) > 1:
            key, status, basis = None, "ambiguous", f"ambiguous: {len(found)} catalogue models have exactly this name or provider id ({', '.join(sorted(found))}); none is chosen"
        elif found:
            key, status = next(iter(found)), "matched"
            basis = ("exact_name: the catalogue model has exactly this name" if named else "exact_provider_id: a provider id of the catalogue model is exactly this") + "; no alias table or fuzzy match was used"
        else:
            key, status, basis = None, "unmatched", "no catalogue model has exactly this name or provider id"
        observation = {**r, "metric": "operational_success_rate", "unit": "percent", "source": ATTRIBUTION, "url": URL, "gateway": GATEWAY, "window_days": WINDOW_DAYS,
                       "window_start": None, "window_end": None, "sample_size": None, "methodology": METHOD, "provenance": PROVENANCE, "limits": LIMITS, "also_keys": also}
        out.append(_row(SOURCE_ID, f"{r['category']}|{r['name']}", key, status, basis, r["name"], None, observation))
    return out


def offering_ids(name: str, entry_name: str, offerings: Iterable[str]) -> List[str]:   # entry_name is kept for callers; only the supplied name decides
    """Only this model's own provider ids that carry this name. Variant ids (``:batch``, ``:free``) and other providers' ids are never included."""
    plain = [o for o in offerings if ":" not in o]
    wanted = {norm_name(name)}
    chosen = [o for o in plain if _tail(o) in wanted]
    return sorted(set(chosen if chosen else plain if len(plain) == 1 else []))


def to_records(rows: Iterable[Dict[str, Any]], offerings_by_key: Dict[str, List[str]], names: Optional[Dict[str, str]] = None) -> Dict[str, List[EvidenceRecord]]:
    out: Dict[str, List[EvidenceRecord]] = {}
    for r in rows:
        if r["source_id"] != SOURCE_ID or r["match_status"] != "matched" or not r["canonical_key"]:
            continue
        o = r["observation"]
        ids = sorted({i for k in [r["canonical_key"], *(o.get("also_keys") or [])] for i in offering_ids(o["name"], "", offerings_by_key.get(k, []))})
        for model_id in ids:
            out.setdefault(model_id, []).append(EvidenceRecord(
                metric="reliability", value=round(o["success_percent"] / 100, 6), unit="0-1 gateway success rate over 30 days", source="APIMODELS gateway (manually supplied snapshot)",
                tier=T2, model_id=model_id, date=o["snapshot_date"], method=f"{METHOD}; snapshot {o['snapshot_date']}; reporting period unknown; sample size unknown",
                rationale=LIMITS, kind="telemetry", url=URL))
    return out
