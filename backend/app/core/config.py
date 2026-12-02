"""
AI Compass - Core Configuration
"""
import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


# Resolve backend/.env relative to this file, so it loads regardless of the
# directory uvicorn is started from.
_ENV_FILE = str(Path(__file__).resolve().parents[2] / ".env")


class Settings(BaseSettings):
    APP_NAME: str = "AI Compass"
    APP_VERSION: str = "1.0.0"

    ALLOWED_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
    ]

    MAX_ESCALATION_ATTEMPTS: int = 2
    PROVIDER_TIMEOUT_SECONDS: float = 30.0
    QUALITY_ACCEPTANCE_THRESHOLD: float = 0.55
    RISK_ACCEPTANCE_THRESHOLD: float = 0.80

    # Real LLM API keys — set in .env
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GROQ_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    # Comma-separated provider names, e.g. "openai" during a billing outage.
    DISABLED_PROVIDERS: str = ""

    # JWT
    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    # PostgreSQL database URL (Neon)
    DATABASE_URL: str = ""
    # Test-only Neon branch/database. Never falls back to DATABASE_URL in tests.
    TEST_DATABASE_URL: str = ""
    # Which dataset the Model Pool and the recommendation engine use: "approved" (curated ecosystem, max 50 entries) or "live" (legacy live catalogue + applications).
    # "registry" (default): candidates come from the model-intelligence registry when it holds VERIFIED evidence for every requirement of the request,
    #   otherwise from the approved ecosystem (disclosed). Without registry tables or records this behaves exactly like "approved".
    # "approved": the approved ecosystem only.  "live": the whole published catalogue (unchanged legacy behaviour).
    POOL_SOURCE: str = "registry"
    # Enable only after the approved live-registry migration is applied.
    LIVE_REGISTRY_ENABLED: bool = False
    # Autonomous model catalogue. Persistence needs the approved migration 20261121_model_catalog.sql; without it
    # the app serves the offline seed catalogue exactly as before.
    CATALOG_PERSISTENCE_ENABLED: bool = False
    # Model-intelligence registry (Artificial Analysis + provider metadata). Everything below is OFF by default.
    ARTIFICIAL_ANALYSIS_API_KEY: str = ""          # secret; loaded from backend/.env only, never logged, never sent to the frontend
    ELEVENLABS_API_KEY: str = ""
    SARVAM_API_KEY: str = ""
    REGISTRY_INTELLIGENCE_ENABLED: bool = False    # allows the sync service to read provider/AA APIs and write the registry_* tables
    BENCHMARK_EVIDENCE_ENABLED: bool = True         # adds the research-benchmark quality records (app/data/benchmarks) to the evidence store ER-PCR reads
    APIMODELS_PERMISSION_CONFIRMED: bool = False    # APIMODELS forbids scraping without written permission: no request is made until this is true
    REGISTRY_EVIDENCE_BRIDGE_ENABLED: bool = True  # lets registry benchmarks reach ER-PCR as EvidenceRecords (data only; no algorithm change)
    AA_CACHE_SECONDS: int = 21600                  # Free tier allows 100 requests per 24 h: never fetch more often than this
    # Bearer secret Vercel Cron sends to /api/catalog/cron. Empty = the cron endpoint is disabled.
    CRON_SECRET: str = ""
    CATALOG_REFRESH_TIME_BUDGET_SECONDS: float = 45.0
    # Seconds a process keeps its cached view before checking the store version again.
    CATALOG_CACHE_SECONDS: int = 30
    # Shared secret for registry refresh/verification endpoints. Empty = disabled.
    REGISTRY_ADMIN_TOKEN: str = ""
    # A provider catalog younger than this is "fresh"; refresh(only_if_stale) skips it.
    REGISTRY_REFRESH_TTL_MINUTES: int = 360
    # Consecutive successful provider lists that omit a model before it becomes "unavailable".
    REGISTRY_MISSING_REFRESHES_BEFORE_UNAVAILABLE: int = 2
    # A successful inference verification older than this no longer admits a live-only model.
    REGISTRY_VERIFICATION_MAX_AGE_DAYS: int = 14
    # Minimum seconds between verification calls for the same model (cost/abuse guard).
    REGISTRY_VERIFICATION_COOLDOWN_SECONDS: int = 600

    # SQLite path retained for migration/backup
    DB_PATH: str = os.path.join(
        os.path.dirname(__file__), "../../../aicompass.db"
    )
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")


settings = Settings()


def _fill_empty_from_env_file(target: Settings, env_file: str = _ENV_FILE) -> None:
    """An environment variable that is set but EMPTY (a terminal that loaded an older, blank line of .env) beats the file and hides the real database address. If
    DATABASE_URL is empty and backend/.env holds a non-empty value, use the file's value. A variable set to a real value always wins. Not applied under pytest, whose
    tests blank these variables on purpose so that they never reach a real database."""
    import sys
    if "pytest" in sys.modules or getattr(target, "DATABASE_URL", None):
        return
    try:
        from dotenv import dotenv_values
        value = (dotenv_values(env_file).get("DATABASE_URL") or "").strip()
    except Exception:
        return
    if value:
        target.DATABASE_URL = value


_fill_empty_from_env_file(settings)
