"""Set up a NEW, empty Postgres for AI Compass: apply every migration, create the account and feedback tables, and (optionally) fill the model catalogue.

    1. Put the new connection string in backend/.env as DATABASE_URL (or another variable, see --env).
    2. python scripts/bootstrap_database.py                  # schema only
       python scripts/bootstrap_database.py --catalogue      # schema plus a full catalogue refresh from the public sources (needs network, a few minutes)

Safe to run again: every migration is idempotent (IF NOT EXISTS), and it refuses to run on a database that already holds accounts unless --force is given, so it can
never be pointed at a live database by accident. It prints no credentials. Existing data from an old database is NOT copied; that database may be unreachable.
What is not rebuilt here: user accounts (people register again) and routing history. Model evidence comes from the committed snapshot, not the database.
"""
import argparse
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def connect(url: str):
    try:
        return psycopg.connect(url, connect_timeout=20, prepare_threshold=None, autocommit=True)       # migrations manage their own BEGIN/COMMIT
    except psycopg.OperationalError as first:
        try:
            ip = socket.getaddrinfo(urlparse(url).hostname, 5432, socket.AF_INET)[0][4][0]
            return psycopg.connect(url, hostaddr=ip, connect_timeout=20, prepare_threshold=None, autocommit=True)
        except psycopg.OperationalError:
            raise
        except Exception:
            raise first


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", default="DATABASE_URL", help="variable in backend/.env holding the NEW database's connection string")
    ap.add_argument("--catalogue", action="store_true", help="also run a full catalogue refresh after the schema is in place")
    ap.add_argument("--force", action="store_true", help="run even if the database already has user accounts")
    args = ap.parse_args()
    url = (dotenv_values(BACKEND / ".env").get(args.env) or "").strip()
    if not url:
        print(f"{args.env} is not set in backend/.env. Nothing was done.")
        return 2
    try:
        conn = connect(url)
    except Exception as exc:
        print("Cannot connect:", str(exc).split("\n")[0][:220])
        return 1
    with conn:
        if conn.execute("SELECT to_regclass('public.users')").fetchone()[0] is not None and not args.force:
            n = conn.execute("SELECT count(*) FROM users").fetchone()[0]
            if n:
                print(f"This database already has {n} user accounts, so it is not empty. Nothing was done (use --force only if you are sure).")
                return 2
        files = sorted((BACKEND / "migrations").glob("*.sql"))
        for f in files:
            conn.execute(f.read_text())
            print("applied", f.name)
    # accounts and feedback tables are created by the application's own stores
    from app.core.config import settings
    settings.DATABASE_URL = url
    from app.services import feedback_store, user_store
    user_store.init_db()
    if hasattr(feedback_store, "init_db"):
        feedback_store.init_db()
    print("account and feedback tables ready")
    if args.catalogue:
        settings.CATALOG_PERSISTENCE_ENABLED = True
        from app.services.catalog import engine, registry, sources as src_mod
        report = engine.refresh(registry.get_store(), src_mod.default_sources(), trigger="manual", force=True, time_budget_seconds=600)
        print("catalogue refresh:", {k: v for k, v in report.__dict__.items() if isinstance(v, (int, str)) or v is None})
    with connect(url) as c:
        tables = c.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'").fetchone()[0]
        print(f"done: {tables} tables, database size {c.execute('SELECT pg_size_pretty(pg_database_size(current_database()))').fetchone()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
