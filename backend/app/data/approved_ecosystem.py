"""The approved Model Pool ("ecosystem").

This is the ONLY list the recommendation engine compares when ``POOL_SOURCE == "approved"`` (the default).
It was supplied by the project owner (7 categories, hard cap of 50 entries) and is curated by hand:

* ``category``   one primary category; ``secondary`` lists other approved categories the same product is
                 documented to serve. A product is stored once and is compared inside every category it serves.
* ``pricing``    the curated access class. Where ``product_facts.json`` holds a quoted, dated official statement, that value is used instead.
* ``strengths``  feature tags taken from each vendor's published positioning. They are matched against features
                 the query asks for. They are NOT benchmark results and carry no numeric quality claim.
* No product carries a quality, speed, reliability or risk number: none has been measured or published, so ER-PCR leaves them unknown. Add dated,
  sourced values as ``EvidenceRecord`` entries (``app/data/evidence_records.py``).

Entries describe where a product can be reached; AI Compass recommends and never calls them.
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

from app.data import product_facts
from app.schemas.model import ModelMetadata

MAX_POOL_SIZE = 50

CATEGORIES: Tuple[str, ...] = ("conversational", "image", "video", "music_voice", "document_design", "api_models", "coding")
CATEGORY_LABELS: Dict[str, str] = {
    "conversational": "Conversational AI", "image": "Image generation", "video": "Video generation",
    "music_voice": "Music & voice", "document_design": "Documents, slides & design",
    "api_models": "API models & inference", "coding": "Coding",
}
# Tie-break order between categories when two score equally (specific artefact categories first, generic chat last).
CATEGORY_PRIORITY: Tuple[str, ...] = ("video", "image", "music_voice", "document_design", "coding", "api_models", "conversational")

_KIND_TO_ENTRY_TYPE = {
    "assistant": "application_integration", "coding_assistant": "application_integration", "design_tool": "application_integration",
    "app_builder": "application_integration", "image_model": "specialized_ai_tool", "video_model": "specialized_ai_tool",
    "audio_model": "specialized_ai_tool", "inference_platform": "inference_model", "model_hub": "inference_model",
}
_CATEGORY_MODALITY = {"conversational": "text", "image": "image", "video": "video", "music_voice": "audio", "document_design": "presentation", "api_models": "text", "coding": "code"}


class _E(NamedTuple):
    slug: str
    name: str
    provider: str
    category: str
    kind: str
    url: str
    description: str
    strengths: Tuple[str, ...]
    secondary: Tuple[str, ...] = ()
    caps: Tuple[str, ...] = ()
    pricing: str = "unknown"          # only set where the vendor documents a free tier / pricing model
    weights: str = "proprietary"
    api: Optional[bool] = None


_CHAT = ("reasoning", "writing", "analysis", "qa", "summarization", "coding", "education", "math", "research", "creative", "translation")

POOL: Tuple[_E, ...] = (
    # ── Conversational AI ───────────────────────────────────────────────────────────────────────────────────────
    _E("claude", "Claude", "Anthropic", "conversational", "assistant", "https://claude.ai/",
       "Anthropic's assistant: long documents, careful writing and analysis, coding help.",
       ("long-context", "writing", "analysis", "reasoning", "coding", "summarization", "document-upload"), caps=_CHAT, pricing="free_tier_limited", api=True),
    _E("chatgpt", "ChatGPT", "OpenAI", "conversational", "assistant", "https://chatgpt.com/",
       "OpenAI's general-purpose assistant: chat, reasoning, coding, files, voice and image input.",
       ("general-purpose", "reasoning", "coding", "writing", "analysis", "multimodal", "voice", "file-analysis"), caps=_CHAT + ("multimodal",), pricing="free_tier_limited", api=True),
    _E("gemini", "Gemini", "Google", "conversational", "assistant", "https://gemini.google.com/",
       "Google's assistant: multimodal input, Google Workspace integration, long context, coding help.",
       ("multimodal", "long-context", "google-workspace", "reasoning", "coding", "research", "slides", "document-generation"),
       secondary=("document_design", "coding"), caps=_CHAT + ("multimodal", "presentation", "document-generation"), pricing="free_tier_limited", api=True),
    _E("perplexity", "Perplexity", "Perplexity AI", "conversational", "assistant", "https://www.perplexity.ai/",
       "Answer engine with live web search and cited sources.",
       ("web-search", "citations", "research", "current-events", "fact-finding", "summarization"), caps=("research", "qa", "analysis", "summarization", "reasoning"), pricing="free_tier_limited", api=True),
    _E("deepseek", "DeepSeek", "DeepSeek", "conversational", "assistant", "https://chat.deepseek.com/",
       "DeepSeek's assistant: strong reasoning, maths and coding; open-weight model family.",
       ("reasoning", "math", "coding", "open-weights", "analysis"), caps=("reasoning", "math", "coding", "analysis", "qa", "writing", "research"), pricing="free_tier_limited", weights="open_weights", api=True),
    _E("grok", "Grok", "xAI", "conversational", "assistant", "https://grok.com/",
       "xAI's assistant with real-time access to posts on X.",
       ("real-time", "social-media", "current-events", "reasoning", "humor"), caps=_CHAT, pricing="free_tier_limited", api=True),
    # ── Image generation ────────────────────────────────────────────────────────────────────────────────────────
    _E("nano-banana", "Nano Banana", "Google", "image", "image_model", "https://gemini.google.com/",
       "Google's Gemini image model: prompt-based image creation and conversational image editing.",
       ("image-editing", "photorealism", "consistent-subjects", "text-prompt", "multi-image-blend"), caps=("image-generation",)),
    _E("firefly", "Adobe Firefly", "Adobe", "image", "image_model", "https://firefly.adobe.com/",
       "Adobe's generative image tool, designed for commercial use and integrated with Creative Cloud.",
       ("commercially-safe", "creative-cloud", "design-workflow", "vector", "image-editing", "text-effects"), caps=("image-generation",), pricing="free_tier_limited"),
    _E("gpt-image-1", "GPT Image 1", "OpenAI", "image", "image_model", "https://platform.openai.com/docs/models/gpt-image-1",
       "OpenAI's image model: accurate text rendering, instruction following and image editing; available by API.",
       ("text-rendering", "instruction-following", "image-editing", "api-access", "photorealism"), caps=("image-generation",), api=True),
    _E("midjourney", "Midjourney", "Midjourney", "image", "image_model", "https://www.midjourney.com/",
       "Image generator known for stylised, artistic output.",
       ("artistic", "stylised", "illustration", "concept-art", "aesthetic"), caps=("image-generation",), pricing="paid_subscription"),
    _E("dall-e-3", "DALL·E 3", "OpenAI", "image", "image_model", "https://openai.com/index/dall-e-3/",
       "OpenAI's earlier image model with strong prompt adherence.",
       ("prompt-adherence", "illustration", "text-prompt"), caps=("image-generation",), api=True),
    _E("flux", "FLUX", "Black Forest Labs", "image", "image_model", "https://bfl.ai/",
       "Black Forest Labs' image models; open-weight variants exist.",
       ("photorealism", "prompt-adherence", "open-weights", "api-access", "image-editing"), caps=("image-generation",), weights="open_weights", pricing="pay_as_you_go", api=True),
    # ── Video generation ────────────────────────────────────────────────────────────────────────────────────────
    _E("sora", "Sora", "OpenAI", "video", "video_model", "https://sora.com/",
       "OpenAI's text-to-video model.",
       ("text-to-video", "cinematic", "realism", "storyboard"), caps=("video-generation",)),
    _E("runway-gen-3", "Runway Gen-3", "Runway", "video", "video_model", "https://runwayml.com/",
       "Runway's video model with creative controls for filmmakers.",
       ("text-to-video", "image-to-video", "creative-controls", "film-production", "motion-control"), caps=("video-generation",), pricing="free_tier_limited"),
    _E("kling", "Kling AI", "Kuaishou", "video", "video_model", "https://klingai.com/",
       "Kuaishou's video generator: text-to-video and image-to-video.",
       ("text-to-video", "image-to-video", "realism", "motion"), caps=("video-generation",), pricing="free_tier_limited"),
    _E("gemini-omni", "Gemini Omni / Veo", "Google", "video", "video_model", "https://deepmind.google/models/veo/",
       "Google's video generation with native audio.",
       ("text-to-video", "native-audio", "cinematic", "realism"), caps=("video-generation",)),
    _E("higgsfield", "Higgsfield AI", "Higgsfield", "video", "video_model", "https://higgsfield.ai/",
       "Video generation app focused on cinematic camera movement and social content.",
       ("camera-control", "cinematic", "social-video", "image-to-video"), caps=("video-generation",), pricing="paid_subscription"),
    # ── Music & voice ───────────────────────────────────────────────────────────────────────────────────────────
    _E("suno", "Suno", "Suno", "music_voice", "audio_model", "https://suno.com/",
       "Generates complete songs, with vocals, from a text prompt.",
       ("music", "song", "vocals", "lyrics-to-song"), caps=("music-generation", "audio-generation"), pricing="free_tier_limited"),
    _E("elevenlabs", "ElevenLabs", "ElevenLabs", "music_voice", "audio_model", "https://elevenlabs.io/",
       "Text-to-speech, voice cloning, dubbing and speech-to-text.",
       ("voice", "text-to-speech", "voice-cloning", "multilingual", "dubbing", "narration", "transcription"), caps=("audio-generation",), pricing="free_tier_limited", api=True),
    _E("lyria", "Lyria", "Google", "music_voice", "audio_model", "https://deepmind.google/models/lyria/",
       "Google DeepMind's music generation model.",
       ("music", "instrumental", "soundtrack"), caps=("music-generation", "audio-generation"), pricing="pay_as_you_go", api=True),
    _E("mureka", "Mureka.ai", "Mureka", "music_voice", "audio_model", "https://www.mureka.ai/",
       "AI music creation: songs, lyrics and instrumentals.",
       ("music", "song", "vocals", "instrumental", "lyrics-to-song"), caps=("music-generation", "audio-generation"), pricing="free_tier_limited"),
    _E("sarvam", "Sarvam AI", "Sarvam AI", "music_voice", "audio_model", "https://www.sarvam.ai/",
       "Indian-language speech and language models: text-to-speech, speech recognition and translation.",
       ("voice", "text-to-speech", "indian-languages", "multilingual", "transcription", "translation"), caps=("audio-generation",), pricing="pay_as_you_go", api=True),
    _E("cartesia", "Cartesia", "Cartesia", "music_voice", "audio_model", "https://cartesia.ai/",
       "Low-latency text-to-speech for real-time voice agents.",
       ("voice", "text-to-speech", "low-latency", "voice-agents", "voice-cloning"), caps=("audio-generation",), pricing="free_tier_limited", api=True),
    _E("gpt-live", "GPT Live", "OpenAI", "music_voice", "audio_model", "https://openai.com/",
       "OpenAI's real-time voice conversation.",
       ("voice", "real-time", "conversational-voice", "voice-agents"), caps=("audio-generation",)),
    # ── Documents, slides & design ──────────────────────────────────────────────────────────────────────────────
    _E("gamma", "Gamma", "Gamma", "document_design", "design_tool", "https://gamma.app/",
       "Generates presentations, documents and simple web pages from a prompt.",
       ("slides", "presentation", "pitch-deck", "documents", "web-pages"), caps=("presentation", "document-generation"), pricing="free_tier_limited"),
    _E("lovable", "Lovable", "Lovable", "document_design", "app_builder", "https://lovable.dev/",
       "Builds web apps and landing pages from a prompt.",
       ("web-app", "landing-page", "prototype", "no-code", "website"), caps=("web-app-generation",), pricing="free_tier_limited"),
    _E("figma", "Figma", "Figma", "document_design", "design_tool", "https://www.figma.com/",
       "Collaborative interface design with AI-assisted generation.",
       ("ui-design", "prototype", "wireframe", "design-system", "collaboration", "mockup"), caps=("design",), pricing="free_tier_limited"),
    _E("canva", "Canva", "Canva", "document_design", "design_tool", "https://www.canva.com/",
       "Design suite with AI tools: presentations, social posts, documents and image generation.",
       ("slides", "presentation", "poster", "social-media", "templates", "brand-kit", "image-generation", "flyer", "document-generation"),
       secondary=("image",), caps=("presentation", "design", "document-generation", "image-generation"), pricing="free_tier_limited"),
    # ── API models & inference ──────────────────────────────────────────────────────────────────────────────────
    _E("huggingface", "Hugging Face", "Hugging Face", "api_models", "model_hub", "https://huggingface.co/models",
       "Model hub and inference providers; the largest open-model catalogue.",
       ("open-weights", "model-hub", "self-host", "fine-tuning", "embeddings", "inference-api", "datasets"), caps=("embedding", "inference-api"), pricing="free_tier_limited", weights="open_weights", api=True),
    _E("ai21", "AI21", "AI21 Labs", "api_models", "inference_platform", "https://www.ai21.com/",
       "AI21's Jamba models, served by API.",
       ("long-context", "enterprise", "inference-api", "private-deployment"), caps=("inference-api",), pricing="pay_as_you_go", api=True),
    _E("openrouter", "OpenRouter", "OpenRouter", "api_models", "inference_platform", "https://openrouter.ai/",
       "One API across many providers' models, with unified billing.",
       ("multi-provider", "unified-api", "model-switching", "inference-api", "fallback-routing"), caps=("inference-api",), pricing="pay_as_you_go", api=True),
    _E("groq", "Groq", "Groq", "api_models", "inference_platform", "https://groq.com/",
       "Very fast hosted inference for open models.",
       ("low-latency", "fast-inference", "open-weights", "inference-api", "speech-to-text"), caps=("inference-api",), pricing="free_tier_limited", api=True),
    # ── Coding ──────────────────────────────────────────────────────────────────────────────────────────────────
    _E("github-copilot", "GitHub Copilot", "GitHub", "coding", "coding_assistant", "https://github.com/features/copilot",
       "Coding assistant inside editors and on GitHub: completion, chat, agents and pull-request help.",
       ("ide", "autocomplete", "pull-requests", "github", "code-review", "agent"), caps=("coding",), pricing="free_tier_limited"),
    _E("cursor", "Cursor", "Anysphere", "coding", "coding_assistant", "https://cursor.com/",
       "AI-first code editor with codebase-aware chat and agent edits.",
       ("ide", "codebase-aware", "multi-file-edit", "agent", "autocomplete", "refactor"), caps=("coding",), pricing="free_tier_limited"),
    _E("amazon-q", "Amazon Q Developer", "Amazon Web Services", "coding", "coding_assistant", "https://aws.amazon.com/q/developer/",
       "AWS's coding assistant: code generation, security scanning, and help with AWS services.",
       ("aws", "cloud", "security-scanning", "ide", "code-transformation", "autocomplete"), caps=("coding",), pricing="free_tier_limited"),
    _E("codex", "Codex", "OpenAI", "coding", "coding_assistant", "https://openai.com/codex/",
       "OpenAI's coding agent for writing, fixing and reviewing code.",
       ("agent", "autonomous-tasks", "code-review", "refactor", "debugging"), caps=("coding",), api=True),
    _E("claude-code", "Claude Code", "Anthropic", "coding", "coding_assistant", "https://www.anthropic.com/claude-code",
       "Anthropic's agentic coding tool for the terminal and IDEs.",
       ("agent", "terminal", "codebase-aware", "multi-file-edit", "refactor", "debugging", "ide"), caps=("coding",), pricing="paid_subscription"),
)

_ID_PREFIX = "eco/"

# Products the provider has retired. The entry is KEPT (history, logs, evaluations) but is permanently excluded from new
# recommendations through the engine's existing lifecycle filter (lifecycle_status "retired" -> "lifecycle_excluded").
# slug -> (retired_on, route the entry represents, official source). Dates are the provider's own.
RETIRED: Dict[str, Tuple[str, str, str]] = {
    "dall-e-3": ("2026-05-12", "OpenAI API", "https://developers.openai.com/api/docs/deprecations"),
    "gpt-image-1": ("2026-10-23", "OpenAI API", "https://developers.openai.com/api/docs/deprecations"),
    "sora": ("2026-04-26", "Sora app and web (the API was retired 2026-09-24)", "https://help.openai.com/en/articles/20001152"),
}

# Products the provider has closed to new users and is winding down. Treated exactly like a retired entry for routing: kept for history, never recommended.
# slug -> (closed_on, what closed, official source).
CLOSED: Dict[str, Tuple[str, str, str]] = {
    "amazon-q": ("2026-05-15", "new sign-ups closed; editor plugins and paid subscriptions end 2027-04-30", "https://aws.amazon.com/blogs/devops/amazon-q-developer-end-of-support-announcement/"),
}
REMOVED = {*RETIRED, *CLOSED}


# Where the official pages state no app context window, the owner-supplied API-variant figure is used (DeepSeek, Grok). Claude, ChatGPT and Gemini keep the
# officially stated, plan-dependent windows and are not filtered on a single number.
_SNIPPET_CONTEXT = {"deepseek", "grok"}


def _snippet_context(slug: str) -> int:
    if slug not in _SNIPPET_CONTEXT:
        return 0
    from app.services.model_intel import snippet_metrics
    return int(snippet_metrics.display(_ID_PREFIX + slug).get("context_window", {}).get("value") or 0)


def _build(e: _E) -> ModelMetadata:
    modalities = sorted({"text", _CATEGORY_MODALITY[e.category]} | ({"image"} if "multimodal" in e.caps else set()) | ({"presentation"} if "presentation" in e.caps else set())
                        | ({"image"} if "image-generation" in e.caps else set()))
    verified = product_facts.router_inputs(e.slug)
    pricing = verified.get("pricing_category", e.pricing)
    return ModelMetadata(
        model_id=_ID_PREFIX + e.slug, model_name=e.name, provider=e.provider, developer=e.provider, model_family=e.name,
        capabilities=list(e.caps), supported_tasks=sorted({*e.caps, *e.strengths}), supported_domains=["general"],
        modality=_CATEGORY_MODALITY[e.category], modalities=modalities, entry_type=_KIND_TO_ENTRY_TYPE[e.kind],
        requires_key=False, authentication_requirement="account", availability="open_at_destination", active=True,
        source="approved_ecosystem", data_provenance="project_owner_approved_list", metadata_status="curated",
        lifecycle_status="retired" if e.slug in REMOVED else "active", routing_eligible=e.slug not in REMOVED, comparison_eligible=e.slug not in REMOVED, execution_available=False,
        lifecycle_reason=(f"Retired by the provider on {RETIRED[e.slug][0]} ({RETIRED[e.slug][1]}). Source: {RETIRED[e.slug][2]}" if e.slug in RETIRED else
                          f"Closed to new users by the provider on {CLOSED[e.slug][0]} ({CLOSED[e.slug][1]}). Source: {CLOSED[e.slug][2]}" if e.slug in CLOSED else None),
        retires_at=(RETIRED.get(e.slug) or CLOSED.get(e.slug) or (None,))[0],
        inference_access_status="not_applicable", external_url=e.url, description=e.description,
        context_window=_snippet_context(e.slug), fallback_priority=50, weights_status=e.weights, api_available=e.api,
        pricing_category=pricing, free_tier_available=True if pricing in {"completely_free", "free_tier_limited"} else None,
        metric_dates=verified["dates"], provider_source=verified.get("source_url"), data_handling_status=verified.get("data_handling_status", "unknown"),
        taxonomy_status="curated", classification_basis="curated", classification_reason="Approved ecosystem list (project owner); features from vendor positioning",
        # No performance numbers: none has been measured or published for these products, so quality, latency, reliability and risk stay unknown.
        estimated_quality=None, estimated_latency=None, estimated_cost=None, reliability=None, risk_level=None,
        metric_provenance={"capabilities": "vendor_published", "quality": "unavailable", "cost": "curated_pricing_category" if pricing != "unknown" else "unavailable",
                           "latency": "unavailable", "reliability": "unavailable", "risk": "unavailable"},
        ecosystem_category=e.category, secondary_categories=list(e.secondary), product_kind=e.kind, strengths=list(e.strengths), ecosystem_approved=True,
        use_categories=[], primary_category="application" if _KIND_TO_ENTRY_TYPE[e.kind] != "inference_model" else "developer",
    )


def approved_models() -> List[ModelMetadata]:
    """Fresh copies of the approved pool (callers may mutate them)."""
    models = [_build(e) for e in POOL]
    assert len(models) <= MAX_POOL_SIZE, f"approved pool exceeds {MAX_POOL_SIZE}"
    return models


def category_counts() -> Dict[str, int]:
    """Entries per primary category (sums to the pool size) and per serving category (a product can serve several)."""
    primary: Dict[str, int] = {c: 0 for c in CATEGORIES}
    serving: Dict[str, int] = {c: 0 for c in CATEGORIES}
    for e in POOL:
        primary[e.category] += 1
        for c in {e.category, *e.secondary}:
            serving[c] += 1
    return {"primary": primary, "serving": serving, "total": len(POOL)}  # type: ignore[dict-item]


def serves(model: ModelMetadata, category: str) -> bool:
    return model.ecosystem_category == category or category in (model.secondary_categories or [])
