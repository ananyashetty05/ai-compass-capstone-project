"""Epoch AI's model table ("All AI models") -> source observations attached to EXISTING catalogue models. Metadata only: nothing here is a score, a
capability or ranking evidence, no catalogue record is created or changed, and no value overwrites another source's.

The table names models by title, not by API id, so a row is attached only through one of two stated links, and only when they do not disagree:
  1. ``verified_alias``: Epoch's own ``model_metadata.csv`` maps result ids to this title (``model_group``), those ids equal catalogue provider ids
     (``epoch.offering_ids``) of ONE model, and the developer agrees;
  2. ``developer_and_name``: the organisation is a registered developer and the title equals the catalogue model's name exactly (case and punctuation
     aside), for ONE model of that developer.
A title whose ids or name fit several catalogue models is ambiguous and attached to none.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import httpx

from app.services.model_intel import epoch
from app.services.model_intel.normalize import norm_name
from app.services.model_intel.observations import _row

SOURCE_ID = "epoch_ai_models"
URL = "https://epoch.ai/data/all_ai_models.csv"
ATTRIBUTION = "Epoch AI, Data on AI models (https://epoch.ai/data/ai-models), CC BY 4.0"
# table column -> field kept. Authors and long abstracts are not needed; estimates of training compute are kept as Epoch's, never as performance.
FIELDS = {"Model": "name", "Organization": "organization", "Domain": "domain", "Task": "task", "Publication date": "published", "Model accessibility": "accessibility",
          "Open model weights?": "open_weights", "Base model": "base_model", "Foundation model": "foundation_model", "Reference": "reference", "Link": "link",
          "Parameters": "parameters", "Training compute (FLOP)": "training_compute_flop", "Confidence": "estimate_confidence", "Training code accessibility": "training_code",
          "Country (of organization)": "country", "Last modified": "last_modified"}


def fetch(client: Optional[httpx.Client] = None) -> bytes:
    return epoch.download(URL, client)


def parse(raw: bytes) -> List[Dict[str, Any]]:
    """One record per table row; an empty cell stays absent. Raises rather than return part of a changed table."""
    if len(raw) > epoch.MAX_DOWNLOAD:
        raise epoch.EpochError("too_large")
    try:
        old = csv.field_size_limit()
        csv.field_size_limit(5_000_000)
        try:
            reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
            rows = list(reader)
        finally:
            csv.field_size_limit(old)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise epoch.EpochError("schema_changed") from exc
    if not rows or not {"Model", "Organization", "Publication date", "Last modified"} <= set(rows[0]):
        raise epoch.EpochError("schema_changed")
    out = [{kept: r[column].strip() for column, kept in FIELDS.items() if (r.get(column) or "").strip()} for r in rows]
    return [r for r in out if r.get("name")]


def read_file(path: Path) -> List[Dict[str, Any]]:
    if Path(path).stat().st_size > epoch.MAX_DOWNLOAD:
        raise epoch.EpochError("too_large")
    return parse(Path(path).read_bytes())


def version_links(archive: bytes) -> Dict[str, List[str]]:
    """Epoch's table title -> the result ids its ``model_metadata.csv`` groups under that title (reasoning-setting suffixes removed)."""
    import zipfile
    try:
        z = zipfile.ZipFile(io.BytesIO(archive))
        rows = csv.DictReader(io.StringIO(z.read("model_metadata.csv").decode("utf-8-sig"), newline=""))
        out: Dict[str, set] = {}
        for r in rows:
            version, group = (r.get("model_version") or "").strip(), (r.get("model_group") or "").strip()
            if version and group:
                out.setdefault(group, set()).add(epoch.split_setting(version)[0])
        return {k: sorted(v) for k, v in out.items()}
    except KeyError:
        return {}                                                  # no alias file: only the developer-and-name link remains
    except (zipfile.BadZipFile, UnicodeDecodeError, csv.Error) as exc:
        raise epoch.EpochError("schema_changed") from exc


def _plain_name(name: str) -> str:
    return norm_name(re.sub(r"^[^:]{2,30}:\s+", "", name))          # "OpenAI: GPT-5" -> "GPT-5"; the developer prefix is checked separately


def observations(records: List[Dict[str, Any]], catalog: Iterable[Any], developers: Dict[str, str], links: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    entries = list(catalog)
    by_name: Dict[tuple, set] = {}
    by_id: Dict[str, set] = {}
    for e in entries:
        by_name.setdefault((e.developer_slug, _plain_name(e.name)), set()).add(e.canonical_key)
        for oid in e.offering_ids:
            by_id.setdefault(oid, set()).add(e.canonical_key)
            if oid.count("/") == 1:
                by_id.setdefault(oid.split("/")[1], set()).add(e.canonical_key)
    developer_of = {e.canonical_key: e.developer_slug for e in entries}
    out, seen = [], {}
    for r in records:
        slugs = {developers[n] for n in (norm_name(o) for o in (r.get("organization") or "").split(",")) if n in developers}
        by_alias = {k for version in links.get(r["name"], []) for k in by_id.get(version, set()) if developer_of[k] in slugs}
        named = {k for slug in slugs for k in by_name.get((slug, _plain_name(r["name"])), set())}
        if len(by_alias) > 1:
            key, status, basis = None, "ambiguous", "ambiguous: Epoch groups several model ids under this title, and they are different catalogue models"
        elif len(named) > 1 and not by_alias:
            key, status, basis = None, "ambiguous", "ambiguous: several catalogue models of this developer have this name"
        elif by_alias and named and not by_alias <= named:
            key, status, basis = None, "ambiguous", "ambiguous: Epoch's model id and the title point to different catalogue models"
        elif by_alias:
            key, status, basis = next(iter(by_alias)), "matched", "verified_alias: Epoch's own model_metadata.csv links this title to a provider id, and the developer agrees"
        elif named:
            key, status, basis = next(iter(named)), "matched", "developer_and_name: registered developer and exactly the same model name"
        else:
            key, status, basis = None, "unmatched", "no catalogue model is linked by a provider id or an exact name of the same developer"
        external = r["name"]
        if external in seen:                                      # the table has a few repeated titles; each row keeps its own record
            external = f"{r['name']}|{r.get('published') or len(seen)}"
        seen[external] = True
        out.append(_row(SOURCE_ID, external, key, status, basis, r["name"], r.get("organization"), {**r, "epoch_result_ids": links.get(r["name"], [])}))
    return out


def by_key(rows: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """canonical key -> the table rows attached to it, newest first. Several rows (for example dated releases) are all shown, none merged."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["source_id"] == SOURCE_ID and r["canonical_key"]:
            out.setdefault(r["canonical_key"], []).append({**r["observation"], "match_basis": r["match_basis"], "source": ATTRIBUTION})
    for found in out.values():
        found.sort(key=lambda x: x.get("published") or "", reverse=True)
    return out
