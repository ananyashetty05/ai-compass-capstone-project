"""Free space in the project's Postgres (Neon) by deleting data the app does not need. DRY RUN unless --apply is given.

    python scripts/free_database_space.py                       # sizes and what WOULD be deleted; changes nothing
    python scripts/free_database_space.py --apply               # delete, then VACUUM FULL the tables it touched
    python scripts/free_database_space.py --apply --logs-days 7 --events-days 30 --test-users

What each rule removes (all are history or logs; none is current catalogue, evidence or account data unless you pass --test-users):
  * registry_source_observations rows that were SUPERSEDED (old versions of an observation; the current row stays).
  * catalog_events older than --events-days (default 90): the lifecycle history shown on a model's page; the catalogue itself is untouched.
  * routing_decision_trace and routing_decision_log older than --logs-days (default 14): past routing decisions and their traces (the largest tables).
  * --test-users only: accounts whose email ends in @example.com, @example.test or @test.com, and their rows in every table with a user_id column.

The connection string is read from backend/.env (DATABASE_URL, or the variable named by --env). It is never printed. Over IPv6-less networks the script retries over
IPv4. If the provider refuses every connection (quota exceeded), free space in the provider's console first (for example delete an unused branch), then run this.
"""
import argparse
import socket
import sys
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from dotenv import dotenv_values

BACKEND = Path(__file__).resolve().parents[1]
TEST_DOMAINS = ("@example.com", "@example.test", "@test.com")


def connect(url: str):
    try:
        return psycopg.connect(url, connect_timeout=20, prepare_threshold=None, autocommit=True)
    except psycopg.OperationalError as first:
        host = urlparse(url).hostname
        try:
            ip = socket.getaddrinfo(host, 5432, socket.AF_INET)[0][4][0]
            return psycopg.connect(url, hostaddr=ip, connect_timeout=20, prepare_threshold=None, autocommit=True)
        except psycopg.OperationalError:
            raise                                          # the IPv4 attempt's error is the informative one (an IPv6-less network only explains the first)
        except Exception:
            raise first


def exists(c, table: str) -> bool:
    return c.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] is not None


def columns(c, table: str) -> set:
    return {r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s", (table,)).fetchall()}


def sizes(c) -> None:
    print("database:", c.execute("SELECT pg_size_pretty(pg_database_size(current_database()))").fetchone()[0])
    for name, size, rows in c.execute("""SELECT relname, pg_size_pretty(pg_total_relation_size(c.oid)), reltuples::bigint FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                                         WHERE n.nspname='public' AND relkind='r' ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 12""").fetchall():
        print(f"  {name:36s}{size:>12s}  ~{rows} rows")


def plan(c, args) -> list:
    """(label, table, where-sql, params). Only tables and columns that exist are included."""
    out = []
    if exists(c, "registry_source_observations") and "superseded_at" in columns(c, "registry_source_observations"):
        out.append(("superseded observation versions", "registry_source_observations", "superseded_at IS NOT NULL", ()))
    if exists(c, "catalog_events") and "occurred_at" in columns(c, "catalog_events"):
        out.append((f"catalogue events older than {args.events_days} days", "catalog_events", "occurred_at < now() - make_interval(days => %s)", (args.events_days,)))
    for table in ("routing_decision_trace", "routing_decision_log"):
        if exists(c, table) and "created_at" in columns(c, table):
            out.append((f"{table} older than {args.logs_days} days", table, "created_at < now() - make_interval(days => %s)", (args.logs_days,)))
    return out


def test_user_ids(c) -> list:
    if not exists(c, "users"):
        return []
    like = " OR ".join(["lower(email) LIKE %s"] * len(TEST_DOMAINS))
    return [r[0] for r in c.execute(f"SELECT user_id FROM users WHERE {like}", tuple(f"%{d}" for d in TEST_DOMAINS)).fetchall()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="delete (default is a dry run)")
    ap.add_argument("--env", default="DATABASE_URL", help="variable in backend/.env holding the connection string")
    ap.add_argument("--logs-days", type=int, default=14)
    ap.add_argument("--events-days", type=int, default=90)
    ap.add_argument("--test-users", action="store_true", help="also delete @example.com / @example.test / @test.com accounts and their rows")
    args = ap.parse_args()
    if args.logs_days < 0 or args.events_days < 0:
        print("days must be zero or more")
        return 2
    url = (dotenv_values(BACKEND / ".env").get(args.env) or "").strip()
    if not url:
        print(f"{args.env} is not set in backend/.env. Nothing was done.")
        return 2
    try:
        c = connect(url)
    except Exception as exc:
        print("Cannot connect:", str(exc).split("\n")[0][:200])
        print("If the message says the quota is exceeded, free space in the provider console first (delete an unused branch), then run this again.")
        return 1
    with c:
        print("BEFORE"); sizes(c)
        touched, total = set(), 0
        steps = plan(c, args)
        ids = test_user_ids(c) if args.test_users else []
        if args.test_users:
            for (table,) in c.execute("SELECT DISTINCT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='user_id' AND table_name <> 'users'").fetchall():
                steps.append((f"{table} rows of test accounts", table, "user_id = ANY(%s)", (ids,)))
            steps.append(("test accounts", "users", "user_id = ANY(%s)", (ids,)))
        print("\n" + ("DELETING" if args.apply else "DRY RUN (nothing is deleted)"))
        for label, table, where, params in steps:
            n = c.execute(f"SELECT count(*) FROM {table} WHERE {where}", params).fetchone()[0]       # fixed table names from this file / information_schema, never user input
            print(f"  {label}: {n} rows")
            if args.apply and n:
                c.execute(f"DELETE FROM {table} WHERE {where}", params)
                touched.add(table); total += n
        if args.apply:
            for table in sorted(touched):
                c.execute(f"VACUUM (FULL, ANALYZE) {table}")
            print(f"\ndeleted {total} rows; reclaimed space with VACUUM FULL on: {', '.join(sorted(touched)) or 'nothing'}")
            print("AFTER"); sizes(c)
        else:
            print("\nRun again with --apply to delete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
