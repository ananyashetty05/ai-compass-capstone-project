
"""
AI Compass - PostgreSQL User Store with JWT auth.
"""
import uuid
import json
from datetime import datetime, timedelta
from typing import Optional

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # keeps routing-only deployments and unit tests importable
    psycopg = None
    dict_row = None
from passlib.context import CryptContext
from jose import jwt, JWTError

from app.schemas.profile import (
    PersistentUserProfile, RoutingPreferences, AccessibilityPreferences,
    RegisterRequest, GROUP_DEFAULT_PREFERENCES
)
from app.core.config import settings
from app.services.routing_engine import familiarity as familiarity_mod
from app.core.logging import get_logger

logger = get_logger(__name__)

pwd_ctx = CryptContext(
    schemes=["pbkdf2_sha256", "bcrypt"],
    deprecated="auto"
)


class DuplicateEmailError(Exception):
    """Raised when registering an email that already exists."""


def _conn():
    if psycopg is None:
        raise RuntimeError("PostgreSQL support is unavailable; install psycopg[binary].")
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured.")
    from app.core import db
    return db.connect(settings.DATABASE_URL, row_factory=dict_row)


def init_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                user_group TEXT NOT NULL,
                routing_preferences TEXT NOT NULL,
                accessibility_preferences TEXT NOT NULL,
                theme_preference TEXT DEFAULT 'system',
                preferences_customized INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)
    logger.info("PostgreSQL users table initialised")


# The familiarity level is stored inside the existing ``routing_preferences`` JSON text, so no database column or migration is needed.
# It is exposed as its own profile field, is never treated as a weight, and every writer of that column must keep it.
_FAMILIARITY_KEY = "familiarity"


def _split_preferences(raw: str):
    """-> (weights dict, chosen familiarity or None). Missing, legacy or invalid stored values mean 'not chosen'."""
    data = json.loads(raw)
    return data, familiarity_mod.parse(data.pop(_FAMILIARITY_KEY, None))


def _pack_preferences(weights: dict, familiarity: Optional[str]) -> str:
    return json.dumps({**weights, **({_FAMILIARITY_KEY: familiarity} if familiarity else {})})


def _row_to_profile(row) -> PersistentUserProfile:
    weights, level = _split_preferences(row["routing_preferences"])
    return PersistentUserProfile(
        user_id=row["user_id"],
        name=row["name"],
        email=row["email"],
        user_group=row["user_group"],
        routing_preferences=RoutingPreferences(**weights),
        familiarity=level or familiarity_mod.DEFAULT,
        familiarity_set=level is not None,
        accessibility_preferences=AccessibilityPreferences(
            **json.loads(row["accessibility_preferences"])
        ),
        theme_preference=row["theme_preference"],
        preferences_customized=bool(row["preferences_customized"]),
    )


def register(req: RegisterRequest, password: str) -> PersistentUserProfile:
    group = req.user_group.lower()
    if group not in GROUP_DEFAULT_PREFERENCES:
        raise ValueError(f"Invalid user_group: {group}")

    user_id = str(uuid.uuid4())
    prefs = req.routing_preferences or RoutingPreferences(
        **GROUP_DEFAULT_PREFERENCES[group]
    )
    acc = req.accessibility_preferences or AccessibilityPreferences()
    customized = req.routing_preferences is not None

    email = req.email.strip().lower()
    with _conn() as c:
        if c.execute("SELECT 1 FROM users WHERE lower(email)=%s", (email,)).fetchone():
            raise DuplicateEmailError(email)
        try:
            c.execute(
                """INSERT INTO users
                   (user_id, name, email, password_hash, user_group,
                    routing_preferences, accessibility_preferences,
                    theme_preference, preferences_customized)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    user_id, req.name, email,
                    pwd_ctx.hash(password),
                    group,
                    _pack_preferences(prefs.model_dump(), req.familiarity),
                    json.dumps(acc.model_dump()),
                    req.theme_preference,
                    int(customized),
                ),
            )
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateEmailError(email) from exc

    logger.info(f"Registered: {user_id} ({group})")
    return get_by_id(user_id)


def login(email: str, password: str) -> Optional[PersistentUserProfile]:
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM users WHERE lower(email)=%s", (email.strip().lower(),)
        ).fetchone()

    if not row or not pwd_ctx.verify(password, row["password_hash"]):
        return None
    return _row_to_profile(row)


def get_by_id(user_id: str) -> Optional[PersistentUserProfile]:
    with _conn() as c:
        row = c.execute(
            "SELECT * FROM users WHERE user_id=%s", (user_id,)
        ).fetchone()

    return _row_to_profile(row) if row else None


def _rewrite_preferences(c, user_id: str, weights: Optional[dict], familiarity: Optional[str]) -> None:
    """Read-modify-write of the shared JSON column under a row lock; whatever is not supplied is kept."""
    row = c.execute("SELECT routing_preferences FROM users WHERE user_id=%s FOR UPDATE", (user_id,)).fetchone()
    if not row:
        return
    current, level = _split_preferences(row["routing_preferences"])
    c.execute("UPDATE users SET routing_preferences=%s WHERE user_id=%s",
              (_pack_preferences(weights if weights is not None else current, familiarity or level), user_id))


def update_preferences(
    user_id: str, prefs: RoutingPreferences, familiarity: Optional[str] = None
) -> Optional[PersistentUserProfile]:
    with _conn() as c:
        _rewrite_preferences(c, user_id, prefs.model_dump(), familiarity)
        c.execute("UPDATE users SET preferences_customized=1 WHERE user_id=%s", (user_id,))

    return get_by_id(user_id)


def update_profile_fields(
    user_id: str,
    name: str = None,
    theme: str = None,
    accessibility: AccessibilityPreferences = None,
    familiarity: str = None
) -> Optional[PersistentUserProfile]:
    with _conn() as c:
        if familiarity:
            # Deliberately leaves preferences_customized alone: choosing a level must not turn group-default weights into stated priorities.
            _rewrite_preferences(c, user_id, None, familiarity)

        if name:
            c.execute(
                "UPDATE users SET name=%s WHERE user_id=%s",
                (name, user_id)
            )

        if theme:
            c.execute(
                "UPDATE users SET theme_preference=%s WHERE user_id=%s",
                (theme, user_id)
            )

        if accessibility:
            c.execute(
                """UPDATE users
                   SET accessibility_preferences=%s WHERE user_id=%s""",
                (json.dumps(accessibility.model_dump()), user_id)
            )

    return get_by_id(user_id)


# ── JWT helpers ──────────────────────────────────────────────────────────────

def create_token(user_id: str) -> str:
    if not settings.JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not configured.")
    expire = datetime.utcnow() + timedelta(
        minutes=settings.JWT_EXPIRE_MINUTES
    )
    return jwt.encode(
        {"sub": user_id, "exp": expire},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_token(token: str) -> Optional[str]:
    if not settings.JWT_SECRET:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM]
        )
        return payload.get("sub")
    except JWTError:
        return None
