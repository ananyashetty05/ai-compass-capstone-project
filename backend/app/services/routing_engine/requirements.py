"""Structured capability requirements for registry-backed candidate discovery: task capability, modalities and per-capability languages.

Deterministic text -> CAPABILITY rules only. Nothing here names a model or a provider. ``applicable`` is False for requests whose artefact the registry's
capability vocabulary does not describe (slides, UI design, 'which app' product questions ...); those stay with the approved product ecosystem.
"""
from __future__ import annotations

import re
from typing import List

from app.services.model_intel import languages as L
from app.services.routing_engine.types import CapabilityRequirement, QueryProfileV2


def _rx(p: str):
    return re.compile(p, re.IGNORECASE)


_TTS = _rx(r"\b(?:text[- ]to[- ]speech|tts|speech synthesis|voice[- ]?overs?|read (?:this |it |the [\w ]{0,20})?(?:aloud|out loud))\b|"
           r"\b(?:convert|turn|synthesi[sz]e)\b[^.?!\n]{0,50}\b(?:to|into)\s+(?:\w+\s+)?(?:speech|audio|spoken)\b|\bgenerate\b[^.?!\n]{0,30}\bspeech\b")
_STT = _rx(r"\b(?:speech[- ]to[- ]text|speech recognition|asr|transcri(?:be|bes|bed|bing|ption|ptions|ber))\b")
_TRANSLATE = _rx(r"\btranslat\w+")
_SPEECH_NOUN = _rx(r"\b(?:speech|spoken|audio|voice|call|calls|meeting|recording|conversation|podcast|interview)\b")
_VIDEO_IN = _rx(r"\b(?:summari[sz]e|analy[sz]e|describe|understand|explain|watch|what happens in)\b[^.?!\n]{0,40}\b(?:video|footage|clip)\b|\bvideo (?:understanding|analysis)\b")
_IMAGE_IN = _rx(r"\b(?:describe|analy[sz]e|read|explain|caption|identify|extract|what(?:'s| is) in)\b[^.?!\n]{0,40}\b(?:image|photo|photograph|screenshot|picture|diagram|chart|scan)\b|"
                r"\b(?:image understanding|visual question)\b|\b(?:this|attached|uploaded) (?:image|photo|screenshot|picture|diagram|chart)\b")
_EMBED = _rx(r"\b(?:embeddings?|vector representations?)\b")
_TOOLS = _rx(r"\b(?:tool[- ]calling|tool use|function[- ]calling)\b")
_NAMES = "|".join(sorted(map(re.escape, L.NAMES), key=len, reverse=True))
_LANG = _rx(r"\b(" + _NAMES + r")\b")
_FROM = _rx(r"\bfrom\s+(" + _NAMES + r")\b")
_TO = _rx(r"\b(?:in)?to\s+(" + _NAMES + r")\b")

# capabilities that name a specific artefact or modality (as opposed to ordinary text answering)
SPECIALISED = {"text-to-speech", "speech-to-text", "speech-translation", "translation", "video-understanding", "image_understanding", "embedding", "tool_calling",
               "image-generation", "video-generation", "coding", "reasoning"}
SPEECH_CAPS = {"text-to-speech", "speech-to-text", "speech-translation"}


def _unique(tags: List[str]) -> List[str]:
    return list(dict.fromkeys(tags))


def derive(query: str, profile: QueryProfileV2) -> CapabilityRequirement:
    text = query.strip()
    langs = _unique([L.NAMES[m.group(1).lower()] for m in _LANG.finditer(text)])
    src = _unique([L.NAMES[m.group(1).lower()] for m in _FROM.finditer(text)])
    dst = _unique([L.NAMES[m.group(1).lower()] for m in _TO.finditer(text)])
    caps: List[str] = []
    in_m, out_m = ["text"], ["text"]
    in_l: List[str] = []
    out_l: List[str] = []
    signals: List[str] = []
    category = profile.category.category if profile.category else None
    declared = set(profile.required_capabilities or [])

    # Code ABOUT a speech/translation system is a coding request, not a request for that capability.
    building = profile.primary_intent in {"coding", "debugging", "architecture"} and re.search(r"\b(?:code|function|script|program|class|api|app|bug)\b", text, re.I)

    if not building and _TRANSLATE.search(text) and _SPEECH_NOUN.search(text) and not _STT.search(text):
        caps, in_m, out_m = ["speech-translation"], ["audio"], ["text"]
        if re.search(r"\binto (?:\w+ )?(?:speech|audio|voice)\b|\bspeech[- ]to[- ]speech\b|\b(?:live|real[- ]?time)\b", text, re.I):
            out_m = ["audio"]
        out_l = dst
        in_l = src or [x for x in langs if x not in dst]
        signals.append("translation of speech")
    elif not building and _TTS.search(text):
        caps, out_m, out_l = ["text-to-speech"], ["audio"], dst or langs
        signals.append("text-to-speech phrase")
    elif not building and _STT.search(text):
        caps, in_m, in_l = ["speech-to-text"], ["audio"], src or langs
        signals.append("speech-to-text phrase")
    elif not building and _TRANSLATE.search(text):
        caps = ["translation"]
        out_l = dst
        in_l = src or ([x for x in langs if x not in dst] if dst else [])
        if not src and not dst:
            out_l = []
            in_l = langs
        signals.append("translation phrase")
    elif _VIDEO_IN.search(text) and "video-generation" not in declared:
        caps, in_m = ["video-understanding"], ["video"]
        signals.append("asks to understand a video")
    elif (_IMAGE_IN.search(text) or profile.primary_intent == "image_analysis") and "image-generation" not in declared:
        caps, in_m = ["image_understanding"], ["image"]
        signals.append("asks to understand an image")
    elif _EMBED.search(text) and not building:
        caps, out_m = ["embedding"], ["embeddings"]
        signals.append("embeddings requested")
    elif "image-generation" in declared:
        caps, out_m = ["image-generation"], ["image"]
        signals.append("image generation intent")
    elif "video-generation" in declared:
        caps, out_m = ["video-generation"], ["video"]
        signals.append("video generation intent")
    elif declared & {"audio-generation", "music-generation", "presentation"} or category in {"document_design", "music_voice", "video", "image"}:
        return CapabilityRequirement(applicable=False, reason="The requested artefact is not described by a verified registry capability; the approved product ecosystem is used.")
    else:
        caps = ["text-generation"]
        if profile.primary_intent in {"coding", "debugging", "architecture"} or category == "coding":
            caps.append("coding")
            signals.append("coding intent")
        if profile.reasoning_requirement == "deep" or (profile.primary_intent in {"reasoning", "math"} and profile.complexity.category in {"complex", "highly_complex"}):
            caps.append("reasoning")
            signals.append(f"reasoning requirement: {profile.reasoning_requirement}")

    # Code ABOUT tool calling does not require it of the answering model; asking the model to USE it does, even inside a coding request.
    if _TOOLS.search(text) and (not building or re.search(r"\b(?:use|using|with|supports?|needs?|requires?)\s+(?:native\s+)?(?:tool|function)[- ](?:calling|use)\b", text, re.I)):
        caps.append("tool_calling")
        signals.append("tool calling requested")

    if caps == ["text-generation"] and not (profile.audience and profile.audience.kind == "developer"):
        # An ordinary question names no capability the registry could verify beyond "writes text". Which assistant to USE is a product question, answered by the
        # approved ecosystem (consumer assistants and their documented features); a developer asking for a text model is answered by the registry.
        return CapabilityRequirement(applicable=False, mentioned_languages=langs, reason="An ordinary question with no specialised capability; the approved Conversational AI products are compared.")

    primary = caps[0]
    # A language is a hard requirement only where the request depends on it: speech and translation. For ordinary text work it is recorded, not enforced.
    if primary not in SPEECH_CAPS | {"translation"}:
        in_l, out_l = [], []
    return CapabilityRequirement(applicable=True, capabilities=_unique(caps), input_modalities=in_m, output_modalities=out_m, input_languages=in_l, output_languages=out_l,
                                 mentioned_languages=langs, specialised=bool(set(caps) & SPECIALISED), signals=signals, reason="; ".join(signals) or "general text request")
