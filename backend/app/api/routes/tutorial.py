"""Model tutorials. Composed from stored records: no model is called, nothing is spent, and the response holds no secrets or internal prompts.
The familiarity level is the signed-in user's saved preference - the request cannot supply a different one."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.routes.auth import require_user
from app.core.logging import get_logger
from app.services import user_store
from app.services.routing_engine import familiarity as familiarity_mod
from app.services.tutorial import compose, facts, task as task_mod

router = APIRouter()
logger = get_logger(__name__)


class TutorialRequest(BaseModel):
    model_id: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f<>]+$")
    provider: Optional[str] = Field(default=None, max_length=80, pattern=r"^[^\x00-\x1f<>]*$")
    query: Optional[str] = Field(default=None, max_length=50000)
    task_type_hint: Optional[str] = Field(default=None, max_length=60)


def _level(uid: str):
    """(level, chosen). A profile that cannot be read gives the default depth rather than no tutorial."""
    try:
        user = user_store.get_by_id(uid)
    except Exception as exc:
        logger.warning("tutorial: profile unavailable (%s)", type(exc).__name__)
        return familiarity_mod.DEFAULT, False
    if not user:
        return familiarity_mod.DEFAULT, False
    return user.familiarity, user.familiarity_set


@router.post("/tutorial")
def model_tutorial(body: TutorialRequest, uid: str = Depends(require_user)):
    level, chosen = _level(uid)
    context = None
    if body.query:
        try:
            context = task_mod.from_query(body.query, body.task_type_hint)
        except Exception as exc:                          # a tutorial without task tailoring is still useful
            logger.warning("tutorial: task context unavailable (%s)", type(exc).__name__)
    try:
        record = facts.resolve(body.model_id, body.provider or None)
        result = compose.build(record, level, context) if record else compose.minimal(body.model_id, body.provider, level)
    except Exception as exc:
        logger.warning("tutorial: composition failed (%s)", type(exc).__name__)
        result = compose.minimal(body.model_id, body.provider, level)
    result["familiarity_chosen"] = chosen
    return result
