"""Standardised capability vocabulary. Keys are the labels the routing engine already requires (understanding.GENERATION_REQUIREMENTS, filtering)
and the labels the catalogue sources already emit (catalog/sources.py). A key here is a *definition*, not a claim that any model has it.
"""
from __future__ import annotations

from typing import Dict, Tuple

VOCAB_VERSION = 2

CAPABILITIES: Dict[str, Tuple[str, str]] = {
    "text-generation": ("Text generation", "Produces text from text input."),
    "coding": ("Coding", "Documented support for code generation or software-engineering tasks."),
    "reasoning": ("Reasoning", "Documented extended-reasoning / thinking mode."),
    "tool_calling": ("Tool calling", "Documented function / tool calling."),
    "structured_output": ("Structured output", "Documented JSON-schema or structured output."),
    "image_understanding": ("Image understanding", "Accepts images as input."),
    "audio_input": ("Audio input", "Accepts audio as input."),
    "file_input": ("File input", "Accepts files (e.g. PDF) as input."),
    "embedding": ("Embedding", "Produces vector embeddings."),
    "image-generation": ("Image generation", "Generates images."),
    "video-generation": ("Video generation", "Generates video."),
    "audio-generation": ("Audio generation", "Generates speech or audio."),
    "music-generation": ("Music generation", "Generates music."),
    "speech-to-text": ("Speech to text", "Transcribes speech."),
    "text-to-speech": ("Text to speech", "Synthesises speech from text."),
    "translation": ("Translation", "Documented text translation."),
    "speech-translation": ("Speech translation", "Takes speech in one language and returns speech or text in another."),
    "general-assistant": ("General assistant", "The provider documents the model for general-purpose chat or everyday work. No specialised capability implies this."),
    "video-understanding": ("Video understanding", "Accepts video as input and answers about it."),
    "presentation": ("Presentation", "Produces presentations."),
}

# Provider API flags -> vocabulary keys. Only flags the provider's own API/docs state are mapped.
ELEVENLABS_FLAGS = {"can_do_text_to_speech": "text-to-speech"}
