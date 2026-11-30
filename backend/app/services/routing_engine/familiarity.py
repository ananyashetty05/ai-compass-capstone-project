"""User familiarity with AI: ``beginner | intermediate | proficient``.

One preference, used in two ways:
  * presentation - how much guidance explanations and tutorials give;
  * routing - ONLY a listing order among candidates whose evidence-credited scores are exactly equal (it replaces the otherwise arbitrary list order).
    It never changes a score, an eligibility decision, a hard constraint, the decision status, or the order of candidates that evidence separates.

The routing use rests on a documented fact about each entry, not on any usability rating (the catalogue has none):
whether it is an application a person uses directly, and whether it documents programmatic (API) access.
A level the user never chose has NO routing effect: the default exists only so that text has a depth to be written at.
"""
from __future__ import annotations

from typing import Any, Optional, Tuple

BEGINNER, INTERMEDIATE, PROFICIENT = "beginner", "intermediate", "proficient"
LEVELS: Tuple[str, ...] = (BEGINNER, INTERMEDIATE, PROFICIENT)
DEFAULT = INTERMEDIATE
LABELS = {BEGINNER: "Beginner", INTERMEDIATE: "Intermediate", PROFICIENT: "Proficient"}
TIE_LABEL = "your familiarity level (scores are exactly equal)"


def parse(value: Any) -> Optional[str]:
    """The level, or None when the value is not one of the three. Never guesses."""
    if not isinstance(value, str):
        return None
    v = value.strip().lower()
    return v if v in LEVELS else None


def ready_to_use(model: Any) -> bool:
    """An application opened and used directly, as opposed to something reached through an API."""
    return getattr(model, "entry_type", "inference_model") not in {"inference_model", "model"}


def programmatic(model: Any) -> bool:
    """Documented programmatic access."""
    return getattr(model, "api_available", None) is True or not ready_to_use(model)


def access_rank(model: Any, level: Optional[str]) -> int:
    """0 = listed first among exact ties. 0 for everyone when no level was chosen or the level is intermediate."""
    if level == BEGINNER:
        return 0 if ready_to_use(model) else 1
    if level == PROFICIENT:
        return 0 if programmatic(model) else 1
    return 0


def effect_statement(level: Optional[str], changed_order: bool) -> str:
    if level is None:
        return "No familiarity level has been chosen, so it had no effect on routing."
    if level == INTERMEDIATE:
        return "Intermediate does not change the order of candidates."
    wanted = "ready-to-use applications" if level == BEGINNER else "options with documented API access"
    if changed_order:
        return (f"Because you chose {LABELS[level]}, {wanted} are listed first among candidates with exactly equal scores. "
                "This is not a quality difference and no score or filter changed.")
    return f"{LABELS[level]} would list {wanted} first among exact ties; it did not change this ranking."
