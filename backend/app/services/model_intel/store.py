"""PostgreSQL persistence for the registry_* tables (migration 20261126_registry_intelligence.sql).

Additive only: this module INSERTs/UPDATEs the new tables and READs the existing catalogue; it never deletes, truncates, or alters anything and it never
creates catalogue models. Writes are idempotent (content hashes) so a repeated sync appends nothing. Sync state reuses ``catalog_sources``.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from app.core.config import settings
from app.services.catalog.state import SourceState, record_dict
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


def sync_record(source_id: str, status: str, data: Dict[str, Any], previous: Optional[Dict[str, Any]], now: str) -> Dict[str, Any]:
    """The ``catalog_sources.data`` payload for a registry source. The catalogue engine loads EVERY row of that table as a ``SourceState``, so this must
    be exactly that shape (a foreign shape makes the whole catalogue fail to load). The payload hash lives in ``etag``, which survives a catalogue save.
    A failed attempt keeps the last successful hash, count and time."""
    prev = previous or {}
    failed = status not in ("ok", "partial")
    return record_dict(SourceState(
        source_id=source_id, kind="model_intelligence", refresh_interval_minutes=max(1, settings.AA_CACHE_SECONDS // 60),
        status="failed" if failed else status, last_attempt_at=now, last_success_at=prev.get("last_success_at") if failed else now,
        consecutive_failures=int(prev.get("consecutive_failures") or 0) + 1 if failed else 0,
        last_count=int(prev.get("last_count") or 0) if failed else int(data.get("models") or 0),
        last_error=data.get("last_error") if failed else None, etag=prev.get("etag") if failed else data.get("content_hash")))


class RegistryStore:
    LOCK_KEY = 7314303                                    # the catalogue engine uses 7314202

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

    def catalog_meta(self) -> Dict[str, Dict[str, Any]]:
        """canonical key -> what kind of model it is (output modalities) and its published context window. Read only."""
        with self._conn() as c:
            rows = c.execute("SELECT canonical_key, data->'output_modalities' AS out, data->'context_window' AS ctx, data->'track' AS track FROM catalog_models").fetchall()
        return {r["canonical_key"]: {"out": list(r["out"] or []), "ctx": r["ctx"] if isinstance(r["ctx"], int) else None, "track": r["track"] if isinstance(r["track"], str) else None} for r in rows}

    def current_model_keys(self) -> set:
        """Catalogue models that are not retired or deprecated (published, or listed and awaiting verification)."""
        with self._conn() as c:
            rows = c.execute("SELECT canonical_key FROM catalog_models WHERE COALESCE(data->>'publication','') <> 'retired' AND COALESCE(data->>'lifecycle','') <> 'deprecated'").fetchall()
        return {r["canonical_key"] for r in rows}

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

    def apply_aa(self, facts: List[N.AAModelFacts], matches: Dict[str, N.Match], evidence_id: int, creator_names: Dict[str, Optional[str]],
                 family: Optional[Dict[str, "N.FamilyPrice"]] = None, family_evidence_id: Optional[int] = None) -> Dict[str, int]:
        """Write one COMPLETE AA snapshot in a single transaction. Returns counters.

        A value that is still listed unchanged keeps its history row (and first-seen time) and is re-pointed at this retrieval, which is the date it was
        last verified. A model-level price this snapshot no longer supports is closed (never deleted), so it stops being current."""
        now = _now()
        stats = {"models": 0, "matched": 0, "candidates": 0, "benchmarks_new": 0, "benchmarks_confirmed": 0, "prices_new": 0, "prices_confirmed": 0,
                 "prices_closed": 0, "family_prices": len(family or {})}
        priced: set = set()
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
                    # Append only when the value differs from the LATEST row, so a value that returns to an earlier one is recorded again.
                    last = c.execute("""SELECT benchmark_id, value FROM registry_benchmarks WHERE canonical_key=%s AND metric_key=%s AND metric_version=%s AND source_id=%s
                                        ORDER BY retrieved_at DESC, benchmark_id DESC LIMIT 1""", (m.canonical_key, d.metric_key, d.metric_version, N.SOURCE_ID)).fetchone()
                    if last and last["value"] == b.value:
                        c.execute("UPDATE registry_benchmarks SET evidence_id = %s WHERE benchmark_id = %s", (evidence_id, last["benchmark_id"]))
                        stats["benchmarks_confirmed"] += 1
                        continue
                    c.execute("""INSERT INTO registry_benchmarks (canonical_key, metric_key, metric_version, value, source_id, evidence_id, retrieved_at)
                                 VALUES (%s,%s,%s,%s,%s,%s,%s)""", (m.canonical_key, d.metric_key, d.metric_version, b.value, N.SOURCE_ID, evidence_id, now))
                    stats["benchmarks_new"] += 1
                if f.price:
                    priced.add((m.canonical_key, f.price.unit))
                    self._write_price(c, m.canonical_key, f.price, evidence_id, now, stats)
            for key, fam in sorted((family or {}).items()):
                priced.add((key, fam.price.unit))
                self._write_price(c, key, fam.price, family_evidence_id or evidence_id, now, stats)
            for row in c.execute("SELECT price_id, canonical_key, unit FROM registry_pricing_history WHERE source_id=%s AND offering_key IS NULL AND valid_to IS NULL",
                                 (N.SOURCE_ID,)).fetchall():
                if (row["canonical_key"], row["unit"]) not in priced:
                    c.execute("UPDATE registry_pricing_history SET valid_to = %s WHERE price_id = %s", (now, row["price_id"]))
                    stats["prices_closed"] += 1
        return stats

    @staticmethod
    def _write_price(c, canonical_key: str, price: "N.PriceFact", evidence_id: int, now, stats: Dict[str, int]) -> None:
        cur_row = c.execute("SELECT price_id, price_hash FROM registry_pricing_history WHERE canonical_key=%s AND offering_key IS NULL AND source_id=%s AND unit=%s AND valid_to IS NULL",
                            (canonical_key, N.SOURCE_ID, price.unit)).fetchone()
        if cur_row and cur_row["price_hash"] == price.hash():
            c.execute("UPDATE registry_pricing_history SET evidence_id = %s WHERE price_id = %s", (evidence_id, cur_row["price_id"]))
            stats["prices_confirmed"] += 1
            return
        if cur_row:
            c.execute("UPDATE registry_pricing_history SET valid_to = %s WHERE price_id = %s", (now, cur_row["price_id"]))
            stats["prices_closed"] += 1
        c.execute("""INSERT INTO registry_pricing_history (canonical_key, offering_key, source_id, unit, currency, input_price, output_price, cache_read_price, cache_write_price, price_hash, evidence_id, valid_from)
                     VALUES (%s,NULL,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (canonical_key, N.SOURCE_ID, price.unit, price.currency, price.input_price, price.output_price, price.cache_read_price, price.cache_write_price, price.hash(), evidence_id, now))
        stats["prices_new"] += 1

    def confirm_listing(self, *args, **kwargs) -> Dict[str, int]:
        """An unchanged snapshot: no new values, but every listed one was verified again today."""
        return self.apply_aa(*args, **kwargs)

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
            row = c.execute("SELECT data FROM catalog_sources WHERE source_id = %s", (source_id,)).fetchone()
            rec = sync_record(source_id, status, data, (row or {}).get("data"), _now().isoformat())
            c.execute("""INSERT INTO catalog_sources (source_id, status, data) VALUES (%s,%s,%s)
                         ON CONFLICT (source_id) DO UPDATE SET status = EXCLUDED.status, data = EXCLUDED.data, updated_at = now()""", (source_id, rec["status"], Jsonb(rec)))

    def source_state(self, source_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as c:
            row = c.execute("SELECT data FROM catalog_sources WHERE source_id = %s", (source_id,)).fetchone()
        return (row or {}).get("data")

    @contextmanager
    def try_lock(self):
        """Single flight for scheduled refreshes. Transaction-scoped (session locks leak behind a transaction pooler)."""
        with self._conn() as c, c.transaction():
            yield c.execute("SELECT pg_try_advisory_xact_lock(%s) AS ok", (self.LOCK_KEY,)).fetchone()["ok"]

    def load_sync_state(self, source_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as c:
            row = c.execute("SELECT status, data FROM catalog_sources WHERE source_id = %s", (source_id,)).fetchone()
        if not row:
            return None
        d = row["data"] or {}
        return {"status": row["status"], "content_hash": d.get("etag"), "models": d.get("last_count"), "last_success_at": d.get("last_success_at")}

    # ── capability / language registry ────────────────────────────────────────
    def evidence_for(self, *, source_id: str, source_kind: str, url: Optional[str], content_hash: Optional[str], note: Optional[str] = None) -> int:
        """The evidence row for this exact retrieval (source, URL, content). Unchanged content re-uses its row, so a repeated sync appends nothing."""
        with self._conn() as c:
            row = c.execute("SELECT evidence_id FROM registry_evidence WHERE source_id=%s AND source_kind=%s AND url IS NOT DISTINCT FROM %s AND content_hash IS NOT DISTINCT FROM %s "
                            "AND note IS NOT DISTINCT FROM %s ORDER BY evidence_id LIMIT 1", (source_id, source_kind, url, content_hash, note)).fetchone()
        return row["evidence_id"] if row else self.add_evidence(source_id=source_id, source_kind=source_kind, url=url, content_hash=content_hash, note=note)

    def upsert_capabilities(self, rows: List[tuple]) -> int:
        """rows: (canonical_key, capability, source_id, status, verification, input_modalities, output_modalities, evidence_id, pivot_language). Only real changes are written."""
        if not rows:
            return 0
        now = _now()
        with self._conn() as c, c.cursor() as cur:
            cur.executemany("""INSERT INTO registry_model_capabilities AS t (canonical_key, capability_key, source_id, status, verification, input_modalities, output_modalities, evidence_id, pivot_language, asserted_at)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (canonical_key, capability_key, source_id) DO UPDATE SET status=EXCLUDED.status, verification=EXCLUDED.verification,
                                 input_modalities=EXCLUDED.input_modalities, output_modalities=EXCLUDED.output_modalities, evidence_id=EXCLUDED.evidence_id, pivot_language=EXCLUDED.pivot_language, asserted_at=EXCLUDED.asserted_at
                               WHERE (t.status, t.verification, t.input_modalities, t.output_modalities, t.evidence_id, t.pivot_language)
                                     IS DISTINCT FROM (EXCLUDED.status, EXCLUDED.verification, EXCLUDED.input_modalities, EXCLUDED.output_modalities, EXCLUDED.evidence_id, EXCLUDED.pivot_language)""",
                            [(*r, now) for r in rows])
            return max(cur.rowcount, 0)

    def upsert_capability_languages(self, rows: List[tuple]) -> int:
        """rows: (canonical_key, capability, language_tag, direction, source_id, verification, evidence_id)."""
        if not rows:
            return 0
        now = _now()
        with self._conn() as c, c.cursor() as cur:
            cur.executemany("""INSERT INTO registry_capability_languages AS t (canonical_key, capability_key, language_tag, direction, source_id, verification, evidence_id, asserted_at)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                               ON CONFLICT (canonical_key, capability_key, language_tag, direction, source_id) DO UPDATE SET verification=EXCLUDED.verification,
                                 evidence_id=EXCLUDED.evidence_id, asserted_at=EXCLUDED.asserted_at
                               WHERE (t.verification, t.evidence_id) IS DISTINCT FROM (EXCLUDED.verification, EXCLUDED.evidence_id)""", [(*r, now) for r in rows])
            return max(cur.rowcount, 0)

    def retract_unasserted(self, asserted: Dict[tuple, set]) -> int:
        """A capability a source no longer states becomes 'unknown' (never deleted). Call only after a fully successful retrieval."""
        n = 0
        with self._conn() as c:
            for (ck, source), caps in asserted.items():
                n += c.execute("UPDATE registry_model_capabilities SET status='unknown', verification='unknown', asserted_at=%s WHERE canonical_key=%s AND source_id=%s "
                               "AND status<>'unknown' AND NOT (capability_key = ANY(%s))", (_now(), ck, source, sorted(caps))).rowcount
        return n

    def capability_rows(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT m.canonical_key, m.capability_key, m.source_id, m.status, m.verification, m.input_modalities, m.output_modalities, m.pivot_language, e.url, e.retrieved_at, e.note
                                FROM registry_model_capabilities m LEFT JOIN registry_evidence e USING (evidence_id)""").fetchall()

    def language_rows(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT l.canonical_key, l.capability_key, l.language_tag, l.direction, l.source_id, l.verification, e.url
                                FROM registry_capability_languages l LEFT JOIN registry_evidence e USING (evidence_id)""").fetchall()

    def prices_for(self, canonical_key: str) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("SELECT source_id, unit, currency, input_price, output_price, cache_read_price, cache_write_price, valid_from, valid_to FROM registry_pricing_history "
                             "WHERE canonical_key=%s ORDER BY valid_from DESC", (canonical_key,)).fetchall()

    def current_prices(self) -> List[Dict[str, Any]]:
        """Every open model-level price in one read, with its source's URL and attribution."""
        with self._conn() as c:
            return c.execute("""SELECT p.canonical_key, p.source_id AS source, p.unit, p.currency, p.input_price, p.output_price, p.valid_from, p.valid_to, e.url, e.attribution,
                                       e.retrieved_at AS verified_at, e.note
                                FROM registry_pricing_history p LEFT JOIN registry_evidence e USING (evidence_id)
                                WHERE p.valid_to IS NULL AND p.offering_key IS NULL ORDER BY p.canonical_key, p.source_id""").fetchall()

    # ── source observations ─────────────────────────────────────────────────
    def record_observations(self, source_id: str, rows: List[Dict[str, Any]], *, complete: bool) -> Dict[str, Any]:
        """One transaction. Same values: the row is re-confirmed (and its identity decision refreshed). Changed values: the old row is closed and a new one
        added. With a COMPLETE response, listings that are gone are closed. Nothing is deleted; a missing table is reported, never raised."""
        now = _now()
        stats = {"observations_new": 0, "observations_confirmed": 0, "observations_closed": 0}
        with self._conn() as c:
            if c.execute("SELECT to_regclass('public.registry_source_observations') AS t").fetchone()["t"] is None:
                return {"observations": "table_missing: apply migration 20261202"}
            current = {r["external_id"]: r for r in c.execute("SELECT observation_id, external_id, content_hash FROM registry_source_observations "
                                                              "WHERE source_id=%s AND superseded_at IS NULL", (source_id,)).fetchall()}
            seen: set = set()
            inserts, confirms, closes = [], [], []
            for row in rows:
                if row["external_id"] in seen:
                    continue
                seen.add(row["external_id"])
                old = current.get(row["external_id"])
                if old and old["content_hash"] == row["content_hash"]:
                    confirms.append((now, row["canonical_key"], row["match_status"], row["match_basis"], row["name"], row["developer"], old["observation_id"]))
                    continue
                if old:
                    closes.append((now, old["observation_id"]))
                inserts.append((source_id, row["external_id"], row["canonical_key"], row["match_status"], row["match_basis"], row["name"], row["developer"],
                                Jsonb(row["observation"]), row["content_hash"], now, now))
            if complete and seen:
                closes += [(now, r["observation_id"]) for k, r in current.items() if k not in seen]
            with c.cursor() as cur:
                if closes:
                    cur.executemany("UPDATE registry_source_observations SET superseded_at=%s WHERE observation_id=%s", closes)
                if confirms:
                    cur.executemany("UPDATE registry_source_observations SET last_seen_at=%s, canonical_key=%s, match_status=%s, match_basis=%s, name=%s, developer=%s "
                                    "WHERE observation_id=%s", confirms)
                if inserts:
                    cur.executemany("""INSERT INTO registry_source_observations (source_id, external_id, canonical_key, match_status, match_basis, name, developer, observation,
                                       content_hash, first_seen_at, last_seen_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", inserts)
        stats.update(observations_new=len(inserts), observations_confirmed=len(confirms), observations_closed=len(closes))
        return stats

    def current_observations(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            if c.execute("SELECT to_regclass('public.registry_source_observations') AS t").fetchone()["t"] is None:
                return []
            return c.execute("""SELECT source_id, external_id, canonical_key, match_status, match_basis, name, developer, observation, first_seen_at, last_seen_at
                                FROM registry_source_observations WHERE superseded_at IS NULL ORDER BY source_id, name, external_id""").fetchall()

    def external_ids(self, status: Optional[str] = None, limit: int = 200, offset: int = 0) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT system, external_id, external_slug, external_name, canonical_key, match_status, match_basis, last_seen_at FROM registry_external_ids
                                WHERE kind='model' AND (%s::text IS NULL OR match_status=%s) ORDER BY external_name LIMIT %s OFFSET %s""", (status, status, limit, offset)).fetchall()

    def status_counts(self) -> Dict[str, Any]:
        with self._conn() as c:
            out: Dict[str, Any] = {}
            for t in ("registry_evidence", "registry_external_ids", "registry_benchmarks", "registry_pricing_history", "registry_model_capabilities", "registry_capability_languages"):
                out[t] = c.execute(f"SELECT count(*) AS n FROM {t}").fetchone()["n"]          # fixed table names, never user input
            out["registry_eval_runs"] = c.execute("SELECT count(*) AS n FROM registry_eval_runs").fetchone()["n"]
            out["sources"] = c.execute("SELECT source_id, status, data->>'last_attempt_at' AS last_attempt_at, data->>'last_success_at' AS last_success_at, data->>'last_error' AS last_error, "
                                       "(data->>'consecutive_failures')::int AS consecutive_failures FROM catalog_sources ORDER BY source_id").fetchall()
        return out

    def add_benchmark(self, canonical_key: str, d: "N.MetricDef", value: float, source_id: str, evidence_id: int) -> None:
        """Appends one measured value (each completed run is part of the history)."""
        with self._conn() as c:
            c.execute("""INSERT INTO registry_metric_definitions (metric_key, metric_version, source_id, name, description, unit, scale_min, scale_max, higher_is_better, task_scopes)
                         VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (metric_key, metric_version) DO NOTHING""",
                      (d.metric_key, d.metric_version, source_id, d.name, d.description, d.unit, d.scale_min, d.scale_max, d.higher_is_better, list(d.task_scopes)))
            c.execute("INSERT INTO registry_benchmarks (canonical_key, metric_key, metric_version, value, source_id, evidence_id, retrieved_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (canonical_key, d.metric_key, d.metric_version, value, source_id, evidence_id, _now()))

    # ── task evaluations ──────────────────────────────────────────────────────
    def save_eval_run(self, run: Dict[str, Any]) -> bool:
        """Stores a run. A repeat of the same unresolved 'pending' state is not stored again, so scheduled or repeated attempts do not pile up."""
        cols = ("run_id", "canonical_key", "task", "capability_key", "language_tag", "dataset_id", "dataset_version", "dataset_sha256", "executor", "endpoint_model_id",
                "status", "reason", "n_cases", "n_scored", "metrics", "cases", "cost_usd", "started_at", "finished_at")
        self.ensure_vocabulary()
        with self._conn() as c:
            if run["status"] == "pending":
                last = c.execute("SELECT status, reason FROM registry_eval_runs WHERE canonical_key=%s AND task=%s AND dataset_sha256=%s ORDER BY started_at DESC LIMIT 1",
                                 (run["canonical_key"], run["task"], run["dataset_sha256"])).fetchone()
                if last and last["status"] == "pending" and last["reason"] == run["reason"]:
                    return False
            c.execute(f"INSERT INTO registry_eval_runs ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})",
                      [Jsonb(run[k]) if k in ("metrics", "cases") else run[k] for k in cols])
        return True

    def eval_runs(self, canonical_key: Optional[str] = None, task: Optional[str] = None, limit: int = 2000) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT run_id, canonical_key, task, capability_key, language_tag, dataset_id, dataset_version, dataset_sha256, executor, endpoint_model_id,
                                       status, reason, n_cases, n_scored, metrics, cost_usd, started_at, finished_at FROM registry_eval_runs
                                WHERE (%s::text IS NULL OR canonical_key=%s) AND (%s::text IS NULL OR task=%s) ORDER BY started_at DESC LIMIT %s""",
                             (canonical_key, canonical_key, task, task, limit)).fetchall()

    # ── reads for the bridge ────────────────────────────────────────────────────
    def current_benchmarks(self) -> List[Dict[str, Any]]:
        with self._conn() as c:
            return c.execute("""SELECT DISTINCT ON (b.canonical_key, b.metric_key, b.metric_version, b.source_id)
                                       b.canonical_key, b.metric_key, b.metric_version, b.value, b.source_id, b.retrieved_at,
                                       d.name, d.unit, d.scale_min, d.scale_max, d.higher_is_better, d.task_scopes, e.url, e.attribution,
                                       COALESCE(e.retrieved_at, b.retrieved_at) AS verified_at
                                FROM registry_benchmarks b
                                JOIN registry_metric_definitions d USING (metric_key, metric_version)
                                LEFT JOIN registry_evidence e ON e.evidence_id = b.evidence_id
                                ORDER BY b.canonical_key, b.metric_key, b.metric_version, b.source_id, b.retrieved_at DESC, b.benchmark_id DESC""").fetchall()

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
