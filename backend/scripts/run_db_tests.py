"""Run the FULL backend suite, including destructive database tests, against a DISPOSABLE database.

    TEST_DATABASE_URL=postgresql://...disposable-branch...  python scripts/run_db_tests.py [pytest args]

Create the disposable database as a NEW Neon branch (never reuse the registry development branch) and delete it afterwards. A branch copies its parent's
data, including user records, so treat it as sensitive. Safety checks: the endpoint must differ from every database in backend/.env, and the Neon branch id
must differ from theirs (read-only checks). Then all migrations and the application's start-up tables are applied, and pytest runs with live-registry
switches off. Connection strings are never printed.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
import db_safety  # noqa: E402


def branch_id(dsn: str):
    import psycopg
    with psycopg.connect(dsn, connect_timeout=20, prepare_threshold=None) as c:
        c.read_only = True
        row = c.execute("SELECT current_setting('neon.branch_id', true)").fetchone()
        c.rollback()
    return row[0] or None


def main(argv) -> int:
    from dotenv import dotenv_values
    values = dotenv_values(BACKEND / ".env")
    dsn = (os.environ.get("TEST_DATABASE_URL") or values.get("TEST_DATABASE_URL") or "").strip()
    if not dsn:
        print("TEST_DATABASE_URL is not set. Create a disposable Neon branch and set it. Nothing was run.")
        return 2
    problem = db_safety.violation(dsn, db_safety.protected_targets(BACKEND / ".env"))
    if problem:
        print(f"Refusing: {problem}. Nothing was run.")
        return 2
    mine = branch_id(dsn)
    if mine:
        for name in db_safety.PROTECTED_SETTINGS:
            other = (values.get(name) or "").strip()
            if other and branch_id(other) == mine:
                print(f"Refusing: TEST_DATABASE_URL is another endpoint of the {name} branch. Nothing was run.")
                return 2
    env = {**os.environ, "TEST_DATABASE_URL": dsn, "LIVE_REGISTRY_ENABLED": "false", "CATALOG_PERSISTENCE_ENABLED": "false"}
    prepare = (
        "import glob,psycopg,os\n"
        "dsn=os.environ['TEST_DATABASE_URL']\n"
        "for f in sorted(glob.glob('migrations/*.sql')):\n"
        "    with psycopg.connect(dsn, prepare_threshold=None) as c: c.execute(open(f).read())\n"
        "from app.services import user_store, feedback_store\n"
        "user_store.init_db(); feedback_store.init_feedback_db()\n")
    if subprocess.run([sys.executable, "-c", prepare], cwd=BACKEND, env={**env, "DATABASE_URL": dsn}).returncode:        # the app creates its tables there
        print("Preparing the disposable database failed. Tests were not run.")
        return 1
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *(argv or ["tests"])], cwd=BACKEND, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
