"""Language names <-> BCP-47 primary subtags. A lookup table only: it makes no claim that any model supports any language."""
from __future__ import annotations

from typing import Dict, Optional

NAMES: Dict[str, str] = {
    "afrikaans": "af", "amharic": "am", "arabic": "ar", "armenian": "hy", "assamese": "as", "azerbaijani": "az", "basque": "eu", "belarusian": "be",
    "bengali": "bn", "bosnian": "bs", "bulgarian": "bg", "burmese": "my", "cantonese": "yue", "catalan": "ca", "cebuano": "ceb", "chinese": "zh", "mandarin": "zh",
    "croatian": "hr", "czech": "cs", "danish": "da", "dutch": "nl", "english": "en", "estonian": "et", "filipino": "fil", "tagalog": "tl", "finnish": "fi",
    "french": "fr", "galician": "gl", "georgian": "ka", "german": "de", "greek": "el", "gujarati": "gu", "hebrew": "he", "hindi": "hi", "hungarian": "hu",
    "icelandic": "is", "indonesian": "id", "italian": "it", "japanese": "ja", "javanese": "jv", "kannada": "kn", "kashmiri": "ks", "kazakh": "kk", "khmer": "km",
    "konkani": "kok", "korean": "ko", "lao": "lo", "latvian": "lv", "lithuanian": "lt", "macedonian": "mk", "maithili": "mai", "malay": "ms", "malayalam": "ml",
    "maltese": "mt", "manipuri": "mni", "maori": "mi", "marathi": "mr", "mongolian": "mn", "nepali": "ne", "norwegian": "no", "odia": "or", "oriya": "or",
    "pashto": "ps", "persian": "fa", "polish": "pl", "portuguese": "pt", "punjabi": "pa", "romanian": "ro", "russian": "ru", "sanskrit": "sa", "santali": "sat",
    "serbian": "sr", "sindhi": "sd", "sinhala": "si", "slovak": "sk", "slovenian": "sl", "somali": "so", "spanish": "es", "swahili": "sw", "swedish": "sv",
    "tamil": "ta", "telugu": "te", "thai": "th", "turkish": "tr", "ukrainian": "uk", "urdu": "ur", "uzbek": "uz", "vietnamese": "vi", "welsh": "cy",
    "bodo": "brx", "dogri": "doi",
}
# ISO 639-2/3 codes seen in provider pages -> primary subtag
THREE: Dict[str, str] = {"hin": "hi", "mar": "mr", "eng": "en", "ben": "bn", "tam": "ta", "tel": "te", "guj": "gu", "kan": "kn", "mal": "ml", "pan": "pa", "urd": "ur", "asm": "as",
                         "nep": "ne", "ori": "or", "snd": "sd", "san": "sa", "spa": "es", "fra": "fr", "deu": "de", "cmn": "zh", "jpn": "ja", "kor": "ko", "ara": "ar", "por": "pt",
                         "rus": "ru", "ita": "it"}
# od-IN is how Sarvam writes Odia; the registered subtag is "or".
ALIASES = {"od": "or"}


def primary(tag: str) -> str:
    base = tag.split("-")[0].lower()
    return ALIASES.get(base, THREE.get(base, base))


def from_name(name: str) -> Optional[str]:
    return NAMES.get(name.strip().lower())
