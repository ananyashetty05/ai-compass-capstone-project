"""Epoch AI benchmark results -> source observations -> ER-PCR quality evidence. No equation, weight, tier or window is defined here.

Source: the hub's official download (https://epoch.ai/benchmarks/use-this-data), live or as a supplied snapshot (folder or zip). EVERY result file is
kept, with its own columns, and shown. Only the declared benchmarks below can become evidence. "external" files were collected by Epoch from other projects:
they keep those projects' licences and methods, and some relay Artificial Analysis figures, so they are never evidence and never counted beside AA.
The composite Epoch Capabilities Index and the model list in the archive are not benchmark results and are not read as results.

Declared before any score was read, from coverage, dates and settings only:
  coding -> MirrorCode, math -> OTIS Mock AIME 2024-2025, reasoning -> GPQA Diamond. One benchmark per task type, so every model is compared on one test.
A result becomes evidence only when ALL hold; otherwise it is kept and shown, with the reason:
  * identity: Epoch's model id equals a catalogue provider id (optionally behind an aggregator's developer namespace) AND the developer agrees;
  * one configuration: Epoch lists a model once per reasoning setting. Figures are never averaged or joined. Where a model has several results on a
    benchmark, one is chosen by a fixed rule that ignores the score (highest-effort setting, then newest run) and its setting is recorded in ``plan``;
    the model may do worse at other settings;
  * the archive's own metadata states the score column and scale, the scaled value is in 0-1, the run is dated and the benchmark is not superseded.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx

from app.services.model_intel.normalize import norm_name
from app.services.model_intel.observations import _row
from app.services.routing_engine.evidence import T2, EvidenceRecord, parse_date

SOURCE_ID = "epoch_ai"
URL = "https://epoch.ai/data/benchmark_data.zip"
ATTRIBUTION = "Epoch AI, Capabilities & benchmarking (https://epoch.ai/benchmarks), CC BY 4.0"
METHOD = "epoch_ai_single_configuration_v1"
MAX_DOWNLOAD, MAX_MEMBER, MAX_TOTAL, MAX_FILES = 25_000_000, 20_000_000, 80_000_000, 400
NOT_RESULTS = {"benchmark_metadata.csv", "model_metadata.csv"}          # and everything under epoch_capabilities_index/ (a composite index)
# columns that say HOW a result was produced; each keeps the source's own name
CONFIG_COLUMNS = ("Agent", "Scaffold", "Harness", "Harness version", "Reasoning effort", "Reasoning", "Tool setting", "Tools", "Shots", "Step budget", "LiveBench Version",
                  "Edit format", "Aggregation", "Frames", "Agent Org")
OMITTED_COLUMNS = ("Training compute (FLOP)", "Training compute notes", "Authors", "Abstract")        # model facts, never benchmark results
DATE_COLUMNS = ("Started at", "Date of evaluation", "Run date", "Evaluation date", "Date")
# file -> name, ER-PCR task type, number of tasks or questions and page (all stated on that page, read 2026-12-01)
BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "mirrorcode.csv": {"name": "MirrorCode", "scope": "coding", "items": 30, "page": "https://epoch.ai/benchmarks/mirrorcode",
                       "covers": "agents rebuilding whole programs without seeing the source code"},
    "otis_mock_aime_2024_2025.csv": {"name": "OTIS Mock AIME 2024-2025", "scope": "math", "items": 45, "page": "https://epoch.ai/benchmarks/otis-mock-aime-2024-2025",
                                     "covers": "competition mathematics"},
    "gpqa_diamond.csv": {"name": "GPQA Diamond", "scope": "reasoning", "items": 198, "page": "https://epoch.ai/benchmarks/gpqa-diamond",
                         "covers": "graduate-level science questions (multiple choice)"},
}
SETTINGS = {"none", "minimal", "low", "medium", "high", "xhigh", "max", "promax", "unknown"}


class EpochError(Exception):
    """``str`` is a short safe kind; never response text."""


def fetch(client: Optional[httpx.Client] = None) -> bytes:
    return download(URL, client)


def download(url: str, client: Optional[httpx.Client] = None) -> bytes:
    own = client is None
    http = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "model-registry-sync"})
    try:
        body = bytearray()
        with http.stream("GET", url) as r:
            if r.status_code != 200:
                raise EpochError("rate_limited" if r.status_code == 429 else "http_error")
            for block in r.iter_bytes():
                body += block
                if len(body) > MAX_DOWNLOAD:
                    raise EpochError("too_large")
        return bytes(body)
    except httpx.HTTPError as exc:
        raise EpochError("network") from exc
    finally:
        if own:
            http.close()


def split_setting(version: str) -> Tuple[str, Optional[str]]:
    base, _, tail = version.rpartition("_")
    return (base, tail) if base and tail in SETTINGS else (version, None)


def _number(raw: Any) -> Optional[float]:
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def read_snapshot(path: Path) -> bytes:
    """A supplied snapshot (the zip, or the folder it unpacks to) as archive bytes. Links and anything that is not a plain file are ignored."""
    path = Path(path)
    if path.is_file():
        if path.stat().st_size > MAX_DOWNLOAD:
            raise EpochError("too_large")
        return path.read_bytes()
    out, total = io.BytesIO(), 0
    with zipfile.ZipFile(out, "w") as z:
        for f in sorted(path.rglob("*")):
            if f.is_symlink() or not f.is_file() or f.suffix.lower() not in (".csv", ".md", ".json"):
                continue
            total += f.stat().st_size
            if total > MAX_TOTAL:
                raise EpochError("too_large")
            z.writestr(f.relative_to(path).as_posix(), f.read_bytes())
    return out.getvalue()


def _first(row: Dict[str, str], names: Iterable[str]) -> Optional[str]:
    return next((row[n].strip() for n in names if (row.get(n) or "").strip()), None)


def _result(file: str, r: Dict[str, str], m: Optional[Dict[str, str]], spec: Optional[Dict[str, Any]], title: str, snapshot: str) -> Optional[Dict[str, Any]]:
    version = (r.get("Model version") or "").strip()
    named = bool(version)
    if not named:                         # Epoch left the model-version cell empty: the row is kept under its published name and can match nothing
        version = (r.get("Name") or "").strip() or "(no model named)"
    base, setting = (split_setting(version) if named else (version, None))
    column = (m or {}).get("score_column") or None
    kept = {k: v.strip() for k, v in r.items() if k and k not in OMITTED_COLUMNS and isinstance(v, str) and v.strip()}
    run = (r.get("id") or "").strip() or "row-" + hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]
    third_party = file.endswith("_external.csv")
    baseline, ceiling = _number((m or {}).get("random_baseline")), _number((m or {}).get("score_ceiling"))
    source = _first(r, ("Source link", "Source Link", "Source"))
    log = _first(r, ("Log viewer", "Logs"))
    stderr_column = next((k for k in r if k and re.search(r"stderr|standard error|\bSE$|\bSD\b", k, re.I) and (r.get(k) or "").strip()), None)
    return {"benchmark": spec["name"] if spec else title, "file": file, "run_id": run, "model_version": version, "model": base, "setting": setting,
            "organization": r.get("Organization") or None, "score": _number(r.get(column)) if column else None, "score_column": column,
            "scale": _number((m or {}).get("scale")) if column else None, "stderr": _number(r.get("stderr")), "stderr_column": stderr_column,
            "stderr_as_published": (r.get(stderr_column) or None) if stderr_column else None,
            "evaluated_at": _first(r, DATE_COLUMNS), "released_at": r.get("Release date") or None, "superseded_by": (m or {}).get("superseded_by") or None,
            "run_by": "third party, collected by Epoch AI" if third_party else "Epoch AI", "source_reference": source, "log_url": log if log and log.startswith("https://") else None,
            "configuration": {k: r[k].strip() for k in CONFIG_COLUMNS if (r.get(k) or "").strip()},
            "random_baseline": baseline, "score_ceiling": ceiling, "benchmark_released_at": (m or {}).get("release_date") or None,
            "higher_is_better": True if baseline is not None and ceiling is not None and ceiling > baseline else None,
            "methodology_url": spec["page"] if spec else None, "dataset_version": snapshot, "has_model_version": named, "columns": kept}


def parse(archive: bytes) -> List[Dict[str, Any]]:
    """Every result in every result file, as published. Read in memory: nothing is extracted to disk. Raises rather than return a partial snapshot."""
    try:
        z = zipfile.ZipFile(io.BytesIO(archive))
        infos = z.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL or any(i.file_size > MAX_MEMBER for i in infos):
            raise EpochError("too_large")

        def table(name: str) -> List[Dict[str, str]]:
            return list(csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig"), newline="")))
        listed = table("benchmark_metadata.csv")
        meta = {m["source_file"]: m for m in listed if m.get("source_file")}
        plain = lambda text: re.sub(r"[^a-z0-9]", "", text.lower())
        unfiled = {plain(m["benchmark"]): m for m in listed if not m.get("source_file")}        # described by the archive, but not tied to a file or a score column
        names = sorted(i.filename for i in infos if i.filename.endswith(".csv") and "/" not in i.filename and i.filename not in NOT_RESULTS)
        for required in BENCHMARKS:                              # the files evidence comes from must be there, with the column their metadata names
            rows = table(required) if required in names else []
            if not rows or required not in meta or meta[required]["score_column"] not in rows[0] or "Model version" not in rows[0]:
                raise EpochError("schema_changed")
        # one stamp for the snapshot: the newest evaluation date anywhere in it
        stamp = max((_first(r, ("Started at",)) or "" for f in names for r in table(f)), default="")[:10]
        out = []
        for file in names:
            m = meta.get(file)
            described = unfiled.get(plain(file[:-4].replace("_external", "")))
            title = (m or described or {}).get("benchmark") or file[:-4].replace("_external", "").replace("_", " ")
            if not m and described:                                  # scale, baseline, ceiling and dates are taken; no score column exists, so no score is claimed
                m = {**described, "score_column": ""}
            rows = table(file)
            if m and rows and m["score_column"] and m["score_column"] not in rows[0]:
                m = {**m, "score_column": ""}                       # the named column is not there: kept, with no score claimed
            seen = set()
            for r in rows:
                result = _result(file, r, m, BENCHMARKS.get(file), title, stamp)
                if result and result["run_id"] not in seen:
                    seen.add(result["run_id"])
                    out.append(result)
        return out
    except EpochError:
        raise
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, csv.Error) as exc:
        raise EpochError("schema_changed") from exc


def offering_ids(model: str, offerings: Iterable[str]) -> List[str]:
    """The provider ids that ARE this model id: equal, or equal after one namespace ("developer/model"). Dated, ":free", ":batch" and other ids differ."""
    return sorted({o for o in offerings if o == model or (o.count("/") == 1 and o.split("/")[1] == model)})


def observations(results: List[Dict[str, Any]], catalog: Iterable[Any], developers: Dict[str, str]) -> List[Dict[str, Any]]:
    entries, out = list(catalog), []
    for r in results:
        slug = developers.get(norm_name(r["organization"] or ""))
        same_id = [e for e in entries if r.get("has_model_version", True) and offering_ids(r["model"], e.offering_ids)]
        agreed = [e for e in same_id if slug and e.developer_slug == slug]
        if len(agreed) == 1:
            key, status, basis = agreed[0].canonical_key, "matched", "provider model id equal, and the developer agrees"
        elif same_id:
            key, status, basis = None, "ambiguous", ("ambiguous: the id belongs to more than one catalogue model" if len(agreed) > 1 else
                                                     "ambiguous: the id matches, but the developer is different or not recorded")
        elif not r.get("has_model_version", True):
            key, status, basis = None, "unmatched", "the source row gives no model version, only a name"
        else:
            key, status, basis = None, "unmatched", "no catalogue offering has this model id"
        out.append(_row(SOURCE_ID, f"{r['file']}|{r['run_id']}", key, status, basis, f"{r['model_version']} on {r['benchmark']}", r["organization"], r))
    return out


def assess(rows: Iterable[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Optional[str]]]:
    """(observation, why it is NOT evidence or None). The one decision both the Model Pool and ER-PCR use."""
    mine = [r for r in rows if r["source_id"] == SOURCE_ID]
    group = lambda r: (r["canonical_key"], r["observation"]["model"], r["observation"]["file"])
    out = []
    for r in mine:
        o, why = r["observation"], None
        value = None if o.get("score") is None or not o.get("scale") else o["score"] * o["scale"]
        if r["match_status"] != "matched" or not r["canonical_key"]:
            why = "its identity is not established with a catalogue model"
        elif o["file"] not in BENCHMARKS:
            if o.get("run_by", "").startswith("third party"):
                why = "Epoch collected it from another source, whose own licence, method and test conditions apply"
            elif not o.get("score_column"):
                why = "the archive's metadata does not say which column is its score"
            elif o.get("superseded_by"):
                why = f"the source says {o['superseded_by']} replaces this benchmark"
            else:
                why = "it is not the one benchmark declared for a task type (a second benchmark would compare models on different tests)"
        elif o.get("superseded_by"):
            why = f"the source says {o['superseded_by']} replaces this benchmark"
        elif value is None or not 0 <= value <= 1:
            why = "the source gives no valid score and scale for it"
        elif parse_date(o.get("evaluated_at")) is None:
            why = "the source gives no test date for it"
        out.append((r, why))
    # Several results for one model and benchmark: ONE is chosen by a fixed rule that never looks at the score: the highest-effort reasoning
    # setting, then the newest run. The others are kept and shown with the reason. The chosen setting is recorded in ``plan``.
    chosen: Dict[tuple, Dict[str, Any]] = {}
    for r, why in out:
        if why is None:
            g = group(r)
            if g not in chosen or _preference(r) > _preference(chosen[g]):
                chosen[g] = r
    final = []
    for r, why in out:
        if why is None and chosen[group(r)] is not r:
            c = chosen[group(r)]["observation"]
            why = (f"another result for the same model and benchmark is used instead: the highest-effort setting, then the newest run "
                   f"('{c.get('setting') or 'default'}', {str(c.get('evaluated_at'))[:10]})")
        final.append((r, why))
    return final


EFFORT = {"max": 6, "xhigh": 5, "high": 4, "medium": 3, "low": 2, "minimal": 1, "none": 0}


def _preference(r: Dict[str, Any]) -> tuple:
    o = r["observation"]
    return (EFFORT.get(str(o.get("setting") or "").lower(), -1), str(o.get("evaluated_at") or ""), r["external_id"])


def to_records(rows: Iterable[Dict[str, Any]], offerings_by_key: Dict[str, List[str]]) -> Dict[str, List[EvidenceRecord]]:
    out: Dict[str, List[EvidenceRecord]] = {}
    for r, why in assess(rows):
        if why:
            continue
        o, spec = r["observation"], BENCHMARKS[r["observation"]["file"]]
        setting = o.get("setting")
        ran = f"run at the '{setting}' reasoning setting; other settings may score lower" if setting and setting != "unknown" else "the reasoning setting is not stated"
        note = (f"{spec['name']}: {spec['covers']}. {spec['items']} tasks, {ran}." + (f" Standard error {o['stderr'] * o['scale']:.3f}." if o.get("stderr") is not None else ""))
        for model_id in offering_ids(o["model"], offerings_by_key.get(r["canonical_key"], [])):
            out.setdefault(model_id, []).append(EvidenceRecord(
                metric="quality", value=round(o["score"] * o["scale"], 6), unit="0-1 benchmark success rate", source=f"{spec['name']} ({ATTRIBUTION})", tier=T2,
                model_id=model_id, date=parse_date(o["evaluated_at"]).isoformat(), scope=spec["scope"], method=f"{METHOD}: {o['score_column']} x published scale {o['scale']:g}",
                sample_size=spec["items"], plan=setting, rationale=note, kind="benchmark", url=spec["page"]))
    return out
