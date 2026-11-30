"""What the user's CURRENT request needs, from the router's own query understanding. The query text itself is never copied into a tutorial."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from app.services.model_intel import languages as L


@dataclass
class TaskContext:
    kind: str
    label: str
    needs: Tuple[str, ...] = ()                   # capability families: any one of them covers the task
    checklist: List[str] = field(default_factory=list)
    brief: List[str] = field(default_factory=list)   # compact version
    input_languages: List[str] = field(default_factory=list)
    output_languages: List[str] = field(default_factory=list)
    sensitive: bool = False
    programming_language: Optional[str] = None

    def fill(self, template: str) -> str:
        """Fills template placeholders from DETECTED facts only (never the query text)."""
        out = template
        if self.programming_language:
            name = self.programming_language.capitalize()
            out = out.replace("[language and version]", f"{name} [version]").replace("[lang/version]", f"{name} [version]")
        source = ", ".join(language_name(t) for t in self.input_languages)
        target = ", ".join(language_name(t) for t in self.output_languages)
        swaps = []
        if self.kind in ("translation", "speech_translation"):
            if source:
                swaps += [("[source language]", source), ("Spoken language: [language]", f"Spoken language: {source}"), ("[src]", source)]
            if target:
                swaps += [("[target language]", target), ("Translate into: [language]", f"Translate into: {target}"), ("[tgt]", target)]
        if self.kind == "stt" and source:
            swaps += [("Spoken language(s): [languages]", f"Spoken language(s): {source}"), ("language hint=[x]", f"language hint={source}")]
        for old, new in swaps:
            out = out.replace(old, new)
        return out


_LANG_NAME = {}
for _name, _tag in L.NAMES.items():
    _LANG_NAME.setdefault(_tag, _name.capitalize())


def language_name(tag: str) -> str:
    return _LANG_NAME.get(L.primary(tag), tag)


# kind -> (label, needed families, full checklist, compact checklist)
GUIDES = {
    "coding": ("coding", ("coding", "ide", "multi_file", "agent"),
               ["The relevant code (only the part that matters)", "The exact error message, if there is one", "What you expected to happen and what happened instead",
                "Constraints: language, version, libraries you may or may not use", "The output you want: a fix, an explanation, tests or a diff"],
               ["Minimal code, exact error, expected behaviour", "State version and constraints; ask for a diff plus tests"]),
    "research": ("research", ("research", "citations", "live_info", "general", "reasoning"),
                 ["Your research question in one sentence", "Scope: time period, region and what to leave out", "Which sources you trust or require",
                  "The structure you want for the answer", "How claims should be verified, including what to mark as uncertain"],
                 ["Question, scope, source criteria, output structure", "Require uncertainty to be marked; verify sources yourself"]),
    "writing": ("writing", ("writing", "text", "general"),
                ["Audience: who will read it", "Tone and style", "Length and format limits", "Facts or phrases that must be kept or avoided", "The creative direction you want"],
                ["Audience, tone, length, invariants"]),
    "summarization": ("summarising", ("summarization", "documents", "writing", "text", "general"),
                      ["The material to summarise", "Who the summary is for", "How long it should be", "What must not be lost: figures, dates, decisions"],
                      ["Source text, audience, length, must-keep items"]),
    "analysis": ("data analysis", ("reasoning", "general", "research"),
                 ["The data or a representative sample, with what each column means", "The question you want answered", "The output format", "Any assumptions it may make"],
                 ["Schema and sample, question, output format; verify calculations"]),
    "math": ("maths or step-by-step reasoning", ("math", "reasoning", "general"),
             ["The complete problem, with all values and conditions", "What you want shown: the answer, the steps, or both", "A way to check the answer independently"],
             ["Complete statement; ask for a verifiable check"]),
    "question": ("a question", ("general", "text", "writing", "research", "reasoning"),
                 ["What you already know", "The level of explanation you want", "An example if the topic is abstract"], ["State prior knowledge and desired level"]),
    "planning": ("planning", ("reasoning", "general", "writing", "text"),
                 ["The goal and deadline", "Fixed constraints such as budget or people", "The format you want, for example a table of steps"], ["Goal, constraints, output format"]),
    "image_generation": ("creating an image", ("image_gen",),
                         ["The main subject and setting", "Style, mood and lighting", "Framing or aspect ratio", "Anything that must not appear"], ["Subject, setting, style, framing; iterate one variable"]),
    "video_generation": ("creating video", ("video_gen",),
                         ["One scene: subject and action", "Setting, lighting and mood", "Camera movement, if you care", "Length and shape, if the product offers a choice"], ["One shot per prompt: subject, action, camera, mood"]),
    "music": ("creating music", ("music",),
              ["Genre and mood", "Instruments and tempo", "Vocals or instrumental, and the topic of any lyrics", "Where you will use it, so you can check the licence"], ["Genre, mood, instrumentation, tempo, vocals; check rights"]),
    "tts": ("turning text into speech", ("tts",),
            ["The final text, exactly as it should be spoken", "The language of the text", "How names, numbers and abbreviations should sound", "A short sample to test before the full text"],
            ["Final text in the target script; normalise numbers and names; test a sample"]),
    "stt": ("transcribing speech", ("stt",),
            ["The clearest recording you have", "The language or languages spoken", "Names and technical terms to watch for", "Time to proofread names and numbers"], ["Clean audio, language hint, key terms; measure WER on your samples"]),
    "translation": ("translating text", ("translation", "languages", "general", "writing", "text"),
                    ["The source and target languages", "Tone: formal or informal", "Terms that must be translated a certain way or left as they are", "A fluent speaker to check anything important"],
                    ["Source/target, register, glossary; verify with a fluent reviewer"]),
    "speech_translation": ("translating speech", ("speech_translation",),
                           ["The spoken language and the language you want", "Whether you need text, audio or both", "A clear recording", "A bilingual person to check important content"],
                           ["Fix source/target and output type; bilingual validation"]),
    "image_analysis": ("understanding an image", ("vision", "multimodal"),
                       ["A clear image", "A specific question about it", "Which part to focus on", "A check of any text or numbers read from the image"], ["Legible image, targeted question; verify extracted values"]),
    "video_analysis": ("understanding a video", ("video_in",),
                       ["The video, within the provider's limits", "The moment or aspect you care about", "A specific question"], ["Timestamps and a targeted question"]),
    "embedding": ("creating embeddings", ("embeddings",), ["The content to index and how you will split it", "How you will measure whether search results are good"], ["Chunking plan and retrieval metric"]),
    "slides": ("building a presentation", ("slides", "doc_gen", "graphic"),
               ["Topic and audience", "Number of slides", "Key points and any source material", "Brand or style requirements"], ["Outline, audience, slide count, sources"]),
    "design": ("design work", ("ui_design", "web_build", "graphic", "design_tools", "slides"),
               ["What is being designed and for whom", "Sizes or screens needed", "Exact text to include", "Brand colours or examples"], ["Users, deliverable sizes, exact copy, brand constraints"]),
}
_INTENT = {"coding": "coding", "debugging": "coding", "architecture": "coding", "research": "research", "writing": "writing", "editing": "writing", "creative": "writing",
           "summarization": "summarization", "data_analysis": "analysis", "extraction": "analysis", "classification": "analysis", "math": "math", "reasoning": "math",
           "planning": "planning", "qa": "question", "education": "question", "translation": "translation", "image_analysis": "image_analysis", "audio_transcription": "stt",
           "image_generation": "image_generation", "video_generation": "video_generation", "music_generation": "music", "audio_generation": "tts", "presentation": "slides"}
_CAPABILITY = {"text-to-speech": "tts", "speech-to-text": "stt", "speech-translation": "speech_translation", "translation": "translation", "image_understanding": "image_analysis",
               "video-understanding": "video_analysis", "embedding": "embedding", "image-generation": "image_generation", "video-generation": "video_generation"}


def from_query(query: str, task_type_hint: Optional[str] = None) -> Optional[TaskContext]:
    from app.services.routing_engine import requirements, understanding
    from app.services.query_hints import TASK_TYPE_HINTS
    if not query or not query.strip():
        return None
    hint = task_type_hint if task_type_hint in TASK_TYPE_HINTS else None
    profile = understanding.analyze(query[:20000], hint)
    need = requirements.derive(query[:20000], profile)
    primary_cap = need.capabilities[0] if need.applicable and need.capabilities else None
    kind = _CAPABILITY.get(primary_cap or "") or _INTENT.get(profile.primary_intent, "question")
    category = profile.category.category if profile.category else None
    if category == "music_voice" and kind in ("tts", "question"):
        kind = "music" if profile.category.required_subtype == "music" else "tts"
    elif category == "document_design" and kind not in ("slides",):
        kind = "design"
    label, families, full, brief = GUIDES[kind]
    ctx = TaskContext(kind, label, families, list(full), list(brief),
                      sensitive=profile.risk.sensitivity not in ("none", "low"))
    if kind in ("tts", "stt", "translation", "speech_translation"):
        ctx.input_languages, ctx.output_languages = list(need.input_languages), list(need.output_languages)
    for req in profile.explicit_requirements:
        if req.kind == "programming_language" and kind == "coding":
            ctx.programming_language = ctx.programming_language or req.value
            ctx.checklist.insert(0, f"Say that you are using {req.value.capitalize()}, and which version")
            ctx.brief.insert(0, f"Language: {req.value.capitalize()}")
        elif req.kind == "output_format":
            ctx.checklist.append(f"Ask for the output as {req.value}, as in your request")
        elif req.kind in ("length_limit", "length_target"):
            ctx.checklist.append(f"Repeat your length requirement ({req.value})")
    return ctx
