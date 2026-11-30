"""A ready-to-adapt prompt for the user's CURRENT kind of request: (detailed, compact). {placeholders} are filled only from facts the router detected
(programming language, human languages, requested format or length) - never from the query text itself."""
from __future__ import annotations

from typing import Dict, Tuple

from app.services.tutorial import prompts as PR

# task kind -> the capability family whose detailed / pro template fits it
FAMILY_FOR_TASK: Dict[str, str] = {
    "coding": "coding", "research": "research", "writing": "writing", "summarization": "summarization", "math": "math", "question": "general", "planning": "reasoning",
    "analysis": "reasoning", "image_generation": "image_gen", "video_generation": "video_gen", "music": "music", "tts": "tts", "stt": "stt", "translation": "translation",
    "speech_translation": "speech_translation", "image_analysis": "vision", "video_analysis": "video_in", "embedding": "embeddings", "slides": "slides", "design": "ui_design",
}


def for_task(kind: str) -> Tuple[str, str, str]:
    """-> (detailed, compact, why) or empty strings when there is no suitable template."""
    p = PR.get(FAMILY_FOR_TASK.get(kind, ""))
    return (p.detailed, p.pro, p.why) if p else ("", "", "")
