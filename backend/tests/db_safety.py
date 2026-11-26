"""Refuses to run database tests (which TRUNCATE tables) against a protected database. Must not import the application (it runs before settings load)."""
import os
from pathlib import Path
from urllib.parse import urlparse

PROTECTED_SETTINGS = ("DATABASE_URL", "REGISTRY_DEV_DATABASE_URL")


def target(dsn: str) -> tuple:
    """Endpoint identity: Neon's pooled and direct hosts are the same database."""
    u = urlparse(dsn)
    return ((u.hostname or "").lower().replace("-pooler.", "."), u.port or 5432, u.path.rstrip("/"))


def protected_targets(env_file: Path, environ=None) -> dict:
    from dotenv import dotenv_values
    environ = os.environ if environ is None else environ
    values = dotenv_values(env_file) if env_file.exists() else {}
    return {target(v.strip()): k for k in PROTECTED_SETTINGS for v in (values.get(k), environ.get(k)) if v and v.strip()}


def violation(test_dsn: str, protected: dict):
    """None if usable, else why not."""
    if urlparse(test_dsn).scheme not in ("postgres", "postgresql") or not urlparse(test_dsn).hostname:
        return "TEST_DATABASE_URL must be a postgresql://host/database URL"
    name = protected.get(target(test_dsn))
    return f"TEST_DATABASE_URL is the same database as {name}; database tests delete data" if name else None
