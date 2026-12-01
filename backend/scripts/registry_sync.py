"""Operator entry point for the model-intelligence registry.

    python scripts/registry_sync.py plan      # fetch + match, read-only database session, writes nothing
    python scripts/registry_sync.py migrate   # apply the registry migrations (20261126 - 20261128) to the DEVELOPMENT branch
    python scripts/registry_sync.py sync      # AA + provider APIs + verified official docs + catalogue metadata -> DEVELOPMENT branch
    python scripts/registry_sync.py scheduled # run only the steps that are due (what the cron endpoint does)
    python scripts/registry_sync.py import-epoch <benchmark_data> <models.csv>   # supplied Epoch AI snapshot -> DEVELOPMENT branch
    python scripts/registry_sync.py import-apimodels <snapshot.md>   # supplied APIMODELS 30-day success-rate table -> DEVELOPMENT branch
    python scripts/registry_sync.py sync official_docs catalog_metadata   # only these steps (spends no Artificial Analysis requests)

``migrate`` and ``sync`` write only to REGISTRY_DEV_DATABASE_URL and refuse to run if it is missing or is the same Neon endpoint and database as
DATABASE_URL (pooled and direct hosts count as the same). There is no flag to override this. Connection strings are never printed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import settings  # noqa: E402
from app.services.model_intel import normalize as N  # noqa: E402
from app.services.model_intel.aa_client import AAError, ArtificialAnalysisClient  # noqa: E402
from app.services.model_intel.adapters.base import AdapterError  # noqa: E402
from app.services.model_intel.adapters.providers import ALL_ADAPTERS  # noqa: E402
from app.services.model_intel.store import RegistryStore  # noqa: E402

MIGRATIONS = [BACKEND / "migrations" / n for n in ("20261126_registry_intelligence.sql", "20261127_registry_capability_verification.sql",
                                                    "20261128_registry_constraints_and_evaluations.sql",
                                                    "20261202_registry_source_observations.sql")]


def _target(dsn: str) -> tuple:
    u = urlparse(dsn)
    return ((u.hostname or "").lower().replace("-pooler.", "."), u.port or 5432, u.path.rstrip("/"))


def dev_dsn(dev: str, primary: str) -> str:
    """The development DSN, or SystemExit. Only URL-form DSNs are accepted, so the two targets can really be compared."""
    if not dev:
        raise SystemExit("REGISTRY_DEV_DATABASE_URL is not set. Create a Neon development branch and put its connection string there. Nothing was written.")
    if urlparse(dev).scheme not in ("postgres", "postgresql") or not urlparse(dev).hostname:
        raise SystemExit("REGISTRY_DEV_DATABASE_URL must be a postgresql://host/database URL. Nothing was written.")
    if primary and _target(dev) == _target(primary):
        raise SystemExit("REGISTRY_DEV_DATABASE_URL points at the same endpoint and database as DATABASE_URL. Refusing to write.")
    return dev


class ReadOnlyStore(RegistryStore):
    def _conn(self):
        c = super()._conn()
        c.read_only = True                      # enforced by the server for every transaction on this connection
        return c


def plan() -> dict:
    store = ReadOnlyStore()
    catalog, slugs = store.catalog_index(), store.creator_slugs()
    report: dict = {"mode": "plan (nothing written)", "catalogue_models": len(catalog), "providers": []}
    try:
        res = ArtificialAnalysisClient().fetch_free_models()
        facts = [N.extract(r, res.intelligence_index_version) for r in res.models]
        matches = N.match_all(facts, catalog, slugs)
        report["artificial_analysis"] = {"status": "ok" if res.complete else "partial", "variants": len(facts), "rejected": res.rejected,
                                         "matched": sum(m.status == "matched" for m in matches.values()),
                                         "ambiguous": sum((m.basis or "").startswith("ambiguous") for m in matches.values()),
                                         "rate_limit_remaining": res.rate_limit.remaining}
    except AAError as e:
        report["artificial_analysis"] = {"status": e.kind}
    for cls in ALL_ADAPTERS:
        a = cls()
        try:
            models = a.list_models().models
            offered = {o for e in catalog if e.developer_slug == a.developer_slug for o in e.offering_ids}
            report["providers"].append({"provider": a.provider, "status": "ok", "listed": len(models), "linked": sum(m.model_id in offered for m in models)})
        except AdapterError as e:
            report["providers"].append({"provider": a.provider, "status": e.kind})
    return report


def main(argv: list) -> int:
    cmd = argv[1] if len(argv) >= 2 else ""
    from app.services.model_intel.sync import SOURCES
    sources = SOURCES if cmd in ("import-epoch", "import-apimodels") else tuple(argv[2:]) or SOURCES
    if (argv[2:] and cmd not in ("sync", "import-epoch", "import-apimodels")) or set(sources) - set(SOURCES):
        print(__doc__)
        return 2
    if cmd == "plan":
        print(json.dumps(plan(), indent=2))
        return 0
    snapshot = [a for a in argv[2:] if a != "--force"] if cmd == "import-epoch" else []
    if cmd == "import-epoch" and len(snapshot) != 2:
        print("usage: python scripts/registry_sync.py import-epoch <benchmark_data folder or zip> <AI models CSV> [--force]")
        return 2
    if cmd == "import-apimodels":
        snapshot = list(argv[2:])
        if len(snapshot) != 1:
            print("usage: python scripts/registry_sync.py import-apimodels <snapshot.md>")
            return 2
    if cmd not in ("migrate", "sync", "scheduled", "import-epoch", "import-apimodels"):
        print(__doc__)
        return 2
    from dotenv import dotenv_values
    dev = os.environ.get("REGISTRY_DEV_DATABASE_URL") or dotenv_values(BACKEND / ".env").get("REGISTRY_DEV_DATABASE_URL") or ""
    dsn = dev_dsn(dev.strip(), settings.DATABASE_URL)
    if cmd == "migrate":
        import psycopg
        with psycopg.connect(dsn, prepare_threshold=None) as c:          # one transaction: all or nothing
            for migration in MIGRATIONS:
                c.execute(migration.read_text())
        print(f"applied {', '.join(m.name for m in MIGRATIONS)} to the development database")
        return 0
    from app.services.model_intel import sync
    if not sync.enabled():
        raise SystemExit("REGISTRY_INTELLIGENCE_ENABLED is false. Nothing was written.")
    store = RegistryStore(dsn)
    from app.services.catalog.store import PgStore
    if cmd == "import-apimodels":                              # a supplied, dated Markdown table; nothing is fetched
        report = sync.import_apimodels_snapshot(store, Path(snapshot[0]))
        print(json.dumps(report, indent=2, default=str))
        return 0 if report["status"] == "ok" else 1
    if cmd == "import-epoch":                                  # a dated snapshot from files, into the development branch
        report = sync.import_epoch_snapshot(store, Path(snapshot[0]), Path(snapshot[1]), force="--force" in argv)
        print(json.dumps(report, indent=2, default=str))
        return 0 if report["status"] == "ok" else 1
    if cmd == "scheduled":                                    # exactly what the cron endpoint runs, against the development branch
        from app.services.model_intel import scheduler
        report = scheduler.run(store, PgStore(dsn), time_budget_seconds=600)
        print(json.dumps(report, indent=2, default=str))
        return 1 if report["status"] == "failed" else 0
    reports = sync.run_all(store, PgStore(dsn), sources)
    print(json.dumps(reports, indent=2, default=str))
    return 1 if any(r.get("status") in ("failed", "conflict") for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
