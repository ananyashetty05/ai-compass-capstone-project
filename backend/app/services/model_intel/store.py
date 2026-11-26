"""PostgreSQL persistence for the registry_* tables (migration 20261126_registry_intelligence.sql).

Additive only: this module INSERTs/UPDATEs the new tables and READs the existing catalogue; it never deletes, truncates, or alters anything and it never
creates catalogue models. Writes are idempotent (content hashes) so a repeated sync appends nothing. Sync state reuses ``catalog_sources``.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from app.core.config import settings
from app.services.model_intel import normalize as N
from app.services.model_intel.vocab import CAPABILITIES, VOCAB_VERSION

try:                                         # same optional-driver pattern as catalog.store
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
except ImportError:                          # pragma: no cover
    psycopg = None


class RegistryUnavailable(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class RegistryStore:
    def __init__(self, dsn: Optional[str] = None):
        self._dsn = dsn or settings.DATABASE_URL
        if psycopg is None or not self._dsn:
            raise RegistryUnavailable("psycopg or DATABASE_URL is not available")

    def _conn(self):
        # prepare_threshold=None: safe behind Neon's transaction pooler
        return psycopg.connect(self._dsn, row_factory=dict_row, connect_timeout=8, prepare_threshold=None)

    # ── catalogue (read only) ────────────────────────────────────────────────
    def catalog_index(self) -> List[N.CatalogEntry]:
        with self._conn() as c:
            models = c.execute("SELECT canonical_key, developer_slug, data FROM catalog_models").fetchall()
            offs = c.execute("SELECT canonical_key, offering_key, data FROM catalog_offerings").fetchall()
        by: Dict[str, list] = {}
        for o in offs:
            d = o["data"] or {}
            oid = d.get("offering_model_id") or o["offering_key"].rsplit("|", 1)[-1]
            by.setdefault(o["canonical_key"], []).append(oid)
        return [N.CatalogEntry(m["canonical_key"], m["developer_slug"], (m["data"] or {}).get("name") or m["canonical_key"], tuple(by.get(m["canonical_key"], []))) for m in models]

    def creator_slugs(self) -> Dict[str, str]:
        with self._conn() as c:
            rows = c.execute("SELECT slug, data FROM catalog_developers").fetchall()
        out: Dict[str, str] = {}
        for r in rows:
            d = r["data"] or {}
            for n in [d.get("name"), r["slug"], *(d.get("aliases") or [])]:
                if isinstance(n, str) and n:
                    out[N.norm_name(n)] = r["slug"]
        return out

    # ── writes ───────────────────────────────────────────────────────────────
    def ensure_vocabulary(self) -> None:
        with self._conn() as c:
            for key, (label, definition) in CAPABILITIES.items():
                c.execute("INSERT INTO registry_capabilities (capability_key, label, definition, vocab_version) VALUES (%s,%s,%s,%s) ON CONFLICT (capability_key) DO NOTHING",
                          (key, label, definition, VOCAB_VERSION))

    def add_evidence(self, *, source_id: str, source_kind: str, url: Optional[str], content_hash: Optional[str], attribution: Optional[str] = None,
                     verified_by: Optional[str] = None, note: Optional[str] = None) -> int:
        with self._conn() as c:
            return c.execute("INSERT INTO registry_evidence (source_id, source_kind, url, retrieved_at, content_hash, attribution, verified_by, note) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING evidence_id",
                             (source_id, source_kind, url, _now(), content_hash, attribution, verified_by, note)).fetchone()["evidence_id"]

    def apply_aa(self, facts: List[N.AAModelFacts], matches: Dict[str, N.Match], evidence_id: int, creator_names: Dict[str, Optional[str]]) -> Dict[str, int]:
        """Write one AA snapshot in a single transaction. Returns counters."""
        now = _now()
        stats = {"models": 0, "matched": 0, "candidates": 0, "benchmarks_new": 0, "prices_new": 0, "prices_closed": 0}
        with self._conn() as c:
            for cid, cname in creator_names.items():
                c.execute("""INSERT INTO registry_external_ids (system, kind, external_id, external_name, first_seen_at, last_seen_at, match_status)
                             VALUES (%s,'creator',%s,%s,%s,%s,'candidate')
                             ON CONFLICT (system, kind, external_id) DO UPDATE SET last_seen_at = EXCLUDED.last_seen_at, external_name = EXCLUDED.external_name""",
                          (N.SOURCE_ID, cid, cname, now, now))
            for f in facts:
                m = matches[f.external_id]
                c.execute("""INSERT INTO registry_external_ids (system, kind, external_id, external_slug, external_name, creator_external_id, canonical_key, match_status, match_basis, first_seen_at, last_seen_at, raw_hash)
                             VALUES (%s,'model',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                             ON CONFLICT (system, kind, external_id) DO UPDATE SET external_slug = EXCLUDED.external_slug, external_name = EXCLUDED.external_name,
                               creator_external_id = EXCLUDED.creator_external_id, last_seen_at = EXCLUDED.last_seen_at, raw_hash = EXCLUDED.raw_hash,
                               canonical_key = CASE WHEN registry_external_ids.match_status = 'rejected' THEN registry_external_ids.canonical_key ELSE EXCLUDED.canonical_key END,
                               match_status = CASE WHEN registry_external_ids.match_status = 'rejected' THEN 'rejected' ELSE EXCLUDED.match_status END,
                               match_basis = CASE WHEN registry_external_ids.match_status = 'rejected' THEN registry_external_ids.match_basis ELSE EXCLUDED.match_basis END""",
                          (N.SOURCE_ID, f.external_id, f.slug, f.name, f.creator_id, m.canonical_key, m.status, m.basis, now, now, f.raw_hash))
                stats["models"] += 1
                if not m.canonical_key:
                    stats["candidates"] += 1
                    continue                                             # facts attach only to catalogue models; candidates keep just their identity
                stats["matched"] += 1
                for b in f.benchmarks:
                    d = b.metric
                    c.execute("""INSERT INTO registry_metric_definitions (metric_key, metric_version, source_id, name, description, unit, scale_min, scale_max, higher_is_better, task_scopes)
                                 VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (metric_key, metric_version) DO NOTHING""",
                              (d.metric_key, d.metric_version, d.source_id, d.name, d.description, d.unit, d.scale_min, d.scale_max, d.higher_is_better, list(d.task_scopes)))
                    vh = json.dumps([d.metric_key, d.metric_version, b.value])
                    cur = c.execute("""INSERT INTO registry_benchmarks (canonical_key, metric_key, metric_version, value, source_id, evidence_id, retrieved_at, value_hash)
                                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (canonical_key, metric_key, metric_version, source_id, value_hash) DO NOTHING""",
                                    (m.canonical_key, d.metric_key, d.metric_version, b.value, N.SOURCE_ID, evidence_id, now, vh))
                    stats["benchmarks_new"] += cur.rowcount
                if f.price:
                    cur_row = c.execute("SELECT price_id, price_hash FROM registry_pricing_history WHERE canonical_key=%s AND offering_key IS NULL AND source_id=%s AND unit=%s AND valid_to IS NULL",
                                        (m.canonical_key, N.SOURCE_ID, f.price.unit)).fetchone()
                    if cur_row and cur_row["price_hash"] == f.price.hash():
                        continue
                    if cur_row:
                        c.execute("UPDATE registry_pricing_history SET valid_to = %s WHERE price_id = %s", (now, cur_row["price_id"]))
                        stats["prices_closed"] += 1
                    c.execute("""INSERT INTO registry_pricing_history (canonical_key, offering_key, source_id, unit, currency, input_price, output_price, cache_read_price, cache_write_price, price_hash, evidence_id, valid_from)
                                 VALUES (%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                              (m.canonical_key, N.SOURCE_ID, f.price.unit, f.price.currency, f.price.input_price, f.price.output_price, f.price.cache_read_price, f.price.cache_write_price, f.price.hash(), evidence_id, now))
                    stats["prices_new"] += 1
        return stats

    def set_capabilities(self, canonical_key: str, source_id: str, evidence_id: Optional[int], statuses: Dict[str, str]) -> None:
        now = _now()
        with self._conn() as c:
            for cap, status in statuses.items():
                c.execute("""INSERT INTO registry_model_capabilities (canonical_key, capability_key, source_id, status, evidence_id, asserted_at) VALUES (%s,%s,%s,%s,%s,%s)
                             ON CONFLICT (canonical_key, capability_key, source_id) DO UPDATE SET status = EXCLUDED.status, evidence_id = EXCLUDED.evidence_id, asserted_at = EXCLUDED.asserted_at""",
                          (canonical_key, cap, source_id, status, evidence_id, now))

    def set_languages(self, canonical_key: str, source_id: str, evidence_id: Optional[int], scope: str, tags: Iterable[str]) -> None:
        now = _now()
        with self._conn() as c:
            for tag in tags:
                c.execute("""INSERT INTO registry_model_languages (canonical_key, language_tag, scope, level, source_id, evidence_id, asserted_at) VALUES (%s,%s,%s,'supported',%s,%s,%s)
                             ON CONFLICT (canonical_key, language_tag, scope, source_id) DO UPDATE SET evidence_id = EXCLUDED.evidence_id, asserted_at = EXCLUDED.asserted_at""",
                          (canonical_key, tag, scope, source_id, evidence_id, now))

    def save_sync_state(self, source_id: str, status: str, data: Dict[str, Any]) -> None:
        with self._conn() as c:
            c.execute("""INSERT INTO catalog_sources (source_id, status, data) VALUES (%s,%s,%s)
                         ON CONFLICT (source_id) DO UPDATE SET status = EXCLUDED.status, data = EXCLUDED.data, updated_at = now()""", (source_id, status, Jsonb(data)))

    def load_sync_state(self, source_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as c:
            row = c.execute("SELECT status, data FROM catalog_sources WHERE source_id = %s", (source_id,)).fetchone()
        return {"status": row["status"], **(row["data"] or {})} if row else None

    # ── reads for the bridge ────────────────────────────────────────────────────
    def current_benchmarks(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT DISTINCT ON (b.canonical_key, b.metric_key, b.metric_version, b.source_id)
                                       b.canonical_key, b.metric_key, b.metric_version, b.value, b.source_id, b.retrieved_at,
                                       d.name, d.unit, d.scale_min, d.scale_max, d.higher_is_better, d.task_scopes, e.url, e.attribution
                                FROM registry_benchmarks b
                                JOIN registry_metric_definitions d USING (metric_key, metric_version)
                                LEFT JOIN registry_evidence e ON e.evidence_id = b.evidence_id
                                ORDER BY b.canonical_key, b.metric_key, b.metric_version, b.source_id, b.retrieved_at DESC""").fetchall()

    def capabilities_by_model(self) -> Dict[str, Dict[str, str]]:
        with self._conn() as c:
            rows = c.execute("SELECT canonical_key, capability_key, status, source_id FROM registry_model_capabilities").fetchall()
        out: Dict[str, Dict[str, list]] = {}
        for r in rows:
            out.setdefault(r["canonical_key"], {}).setdefault(r["capability_key"], []).append(r["status"])
        return {k: {cap: resolve_status(sts) for cap, sts in v.items()} for k, v in out.items()}


def resolve_status(statuses: List[str]) -> str:
    """Several sources may speak about one capability. 'supported' only if nobody says unsupported; a conflict is reported as 'unknown', not resolved by guessing."""
    s = set(statuses)
    if "supported" in s and "unsupported" in s:
        return "unknown"
    if "supported" in s:
        return "supported"
    if "unsupported" in s:
        return "unsupported"
    return "unknown"
