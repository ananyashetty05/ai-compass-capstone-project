"""Official-documentation enrichment, verified at ingestion time.

``app/data/official_model_facts.json`` says WHERE each fact is published. This module fetches the page, keeps a claim only if all its evidence strings are
present, and extracts languages from the named section of the page as fetched. Nothing is carried over from memory: a page that cannot be fetched, or whose
wording changed, yields no claim and is reported. Language support is only ever recorded per capability, never inherited from another capability.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from app.services.model_intel import languages as L

MANIFEST = Path(__file__).resolve().parents[2] / "data" / "official_model_facts.json"
ALLOWED_HOSTS = {"docs.sarvam.ai", "elevenlabs.io", "developers.openai.com", "ai.google.dev", "aistudio.google.com", "platform.claude.com"}
MAX_BYTES = 3_000_000
SOURCE_ID = "official_docs"


@dataclass
class Claim:
    capability: str
    page: str
    url: str
    input_modalities: Tuple[str, ...]
    output_modalities: Tuple[str, ...]
    evidence: str
    languages: List[Tuple[str, str]] = field(default_factory=list)          # (tag, direction)
    language_url: Optional[str] = None
    pivot_language: Optional[str] = None                                     # documented only to or from this language


@dataclass
class DocModel:
    developer: str
    provider: str
    model_id: str
    name: str
    claims: List[Claim] = field(default_factory=list)
    deprecated: bool = False
    expires_at: Optional[str] = None


def load_manifest(path: Path = MANIFEST) -> dict:
    return json.loads(path.read_text())


def fetch_page(url: str, client: Optional[httpx.Client] = None) -> str:
    http = client or httpx.Client(follow_redirects=False, timeout=30.0)
    try:
        for _ in range(4):                                    # redirects are followed only while they stay on the allow-list
            u = httpx.URL(url)
            if u.scheme != "https" or u.host not in ALLOWED_HOSTS:
                raise ValueError("destination not allowed")
            r = http.get(url, headers={"User-Agent": "docs-reader/1.0"})
            if r.status_code in (301, 302, 303, 307, 308):
                url = str(u.join(r.headers["location"]))
                continue
            if r.status_code != 200 or len(r.content) > MAX_BYTES:
                raise ValueError(f"HTTP {r.status_code}")
            return r.text
        raise ValueError("too many redirects")
    finally:
        if client is None:
            http.close()


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def section(text: str, start: str, end: str) -> Optional[str]:
    """Text from the heading line ``start`` up to the next heading that begins with ``end``. Headings are matched as whole lines (prefix before attributes)."""
    def heading(h: str, pos: int) -> Optional[re.Match]:
        return re.compile(r"^" + re.escape(h) + r"(?=\s*$|\s+\{)", re.M).search(text, pos)
    a = heading(start, 0)
    if not a:
        return None
    b = heading(end, a.end()) or re.compile(r"^" + re.escape(end), re.M).search(text, a.end())
    return text[a.end(): b.start() if b else a.end() + 6000]


def extract_languages(body: str, fmt: str, column: int = 0) -> List[str]:
    tags: List[str] = []
    if fmt == "code":                                          # `hi-IN` or | hi-IN |
        tags = re.findall(r"[`| ]([a-z]{2,3})-(?:IN)\b", body)
    elif fmt == "paren":                                       # "Hindi (hi)" / "Marathi (mar)"; accepted only when name and code agree with the table
        for name, code in re.findall(r"([A-Z][a-zA-Z]+)\s*\(([a-z]{2,3})\)", body.replace("\n", " ")):
            want = L.from_name(name)
            # a two-letter code must agree with the name; a three-letter code we have no mapping for is carried by the explicit name
            if want and (L.primary(code) == want or (len(code) == 3 and code not in L.THREE)):
                tags.append(want)
    elif fmt == "names":                                       # comma-separated language names
        for piece in re.split(r"[,\n*]|\band\b", re.sub(r"\([^)]*\)", "", body)):
            tag = L.from_name(piece.strip(" ."))
            if tag:
                tags.append(tag)
    elif fmt == "table_column":                                # | Hindi | tick | tick |
        for line in body.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) > column and "✔" in cells[column]:
                tag = L.from_name(cells[0])
                if tag:
                    tags.append(tag)
    elif fmt == "table_codes":                                 # | Marathi | mr | Hindi | hi |
        for line in body.splitlines():
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            for name, code in zip(cells, cells[1:]):
                want = L.from_name(name)
                if want and L.primary(code) == want:
                    tags.append(want)
    return sorted({L.primary(t) for t in tags})


def _badge_supported(text: str, label: str) -> bool:
    return bool(re.search(r"\[\*\*" + re.escape(label) + r"\*\*\]\([^)]*\)\s*\{% badge [^%]*type=\"supported\"", text))


def collect(manifest: Optional[dict] = None, fetch: Callable[[str], str] = fetch_page) -> Tuple[List[DocModel], Dict[str, dict], List[dict]]:
    """-> (models with verified claims, {page: {url, hash}}, problems)."""
    man = manifest or load_manifest()
    pages, meta, problems = {}, {}, []
    for name, url in man["pages"].items():
        try:
            pages[name] = fetch(url)
            meta[name] = {"url": url, "hash": hashlib.sha256(pages[name].encode()).hexdigest()}
        except Exception as exc:                                # reported, never silently skipped
            problems.append({"page": name, "problem": f"fetch failed: {type(exc).__name__}"})

    def has(page: str, needle: str) -> bool:
        return page in pages and squash(needle) in squash(pages[page])

    out: List[DocModel] = []
    for m in man["models"]:
        dm = DocModel(m["developer"], m["provider"], m["model_id"], m["name"])
        dep = m.get("deprecation_evidence")
        if m.get("deprecated") and dep and has(dep["page"], dep["evidence"]):
            dm.deprecated, dm.expires_at = True, m.get("expires_at")
        for c in m["claims"]:
            where = {"model": m["model_id"], "capability": c["capability"]}
            missing = [e for e in c["evidence"] if not has(c["page"], e)]
            if missing or (c.get("supported_badge") and not (c["page"] in pages and _badge_supported(pages[c["page"]], c["supported_badge"]))):
                problems.append({**where, "problem": "evidence not found", "missing": missing or [c.get("supported_badge")]})
                continue
            pivot = c.get("pivot")
            if pivot and not has(c["page"], pivot["evidence"]):                # without its restriction the claim would be too broad, so it is dropped
                problems.append({**where, "problem": "evidence not found", "missing": [pivot["evidence"]]})
                continue
            claim = Claim(c["capability"], c["page"], meta[c["page"]]["url"], tuple(c["in"]), tuple(c["out"]), c["evidence"][0], pivot_language=pivot["tag"] if pivot else None)
            spec = c.get("languages")
            if spec:
                body = section(pages[spec["page"]], *spec["section"]) if spec["page"] in pages else None
                tags = extract_languages(body, spec["format"], spec.get("column", 0)) if body else []
                tags = [t for t in tags if t not in spec.get("exclude", [])]
                if not tags:
                    problems.append({**where, "problem": "no languages extracted; capability kept without language claims"})
                else:
                    claim.language_url = meta[spec["page"]]["url"]
                    claim.languages = [(t, d) for t in tags for d in spec["directions"]]
            for fx in c.get("fixed_languages", []):
                if has(c["page"], fx["evidence"]):
                    claim.languages.append((fx["tag"], fx["direction"]))
            dm.claims.append(claim)
        if dm.claims:
            out.append(dm)
    return out, meta, problems
