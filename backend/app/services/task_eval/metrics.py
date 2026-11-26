"""Pure, deterministic metrics. Text is NFC-normalised, case-folded and stripped of punctuation (including the Devanagari danda) before comparison."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import List, Sequence, Tuple


def normalise(text: str) -> str:
    t = unicodedata.normalize("NFC", text or "").casefold()
    t = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in t)          # punctuation and symbols; vowel signs (category M) are kept
    return re.sub(r"\s+", " ", t.replace("\u200c", "").replace("\u200d", "")).strip()


def _distance(ref: Sequence, hyp: Sequence) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i]
        for j, h in enumerate(hyp, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h)))
        prev = cur
    return prev[-1]


def error_rate(pairs: List[Tuple[str, str]], unit: str) -> float:
    """Corpus-level WER (unit='word') or CER (unit='char'): total edits / total reference units. May exceed 1. pairs = (reference, hypothesis)."""
    split = (lambda s: s.split()) if unit == "word" else (lambda s: list(s.replace(" ", "")))
    edits = total = 0
    for ref, hyp in pairs:
        r, h = split(normalise(ref)), split(normalise(hyp))
        edits, total = edits + _distance(r, h), total + len(r)
    if total == 0:
        raise ValueError("references are empty")
    return edits / total


def chrf(pairs: List[Tuple[str, str]], max_n: int = 6, beta: float = 2.0) -> float:
    """Corpus chrF2 (character n-gram F-score), 0-100. A surface-overlap measure: it does not by itself establish that meaning was preserved."""
    match, ref_n, hyp_n = Counter(), Counter(), Counter()
    for ref, hyp in pairs:
        r, h = normalise(ref).replace(" ", ""), normalise(hyp).replace(" ", "")
        for n in range(1, max_n + 1):
            rg, hg = Counter(r[i:i + n] for i in range(len(r) - n + 1)), Counter(h[i:i + n] for i in range(len(h) - n + 1))
            match[n] += sum((rg & hg).values())
            ref_n[n] += sum(rg.values())
            hyp_n[n] += sum(hg.values())
    scores = []
    for n in range(1, max_n + 1):
        if ref_n[n] == 0:
            continue
        p, rc = (match[n] / hyp_n[n] if hyp_n[n] else 0.0), match[n] / ref_n[n]
        scores.append((1 + beta ** 2) * p * rc / (beta ** 2 * p + rc) if p + rc else 0.0)
    if not scores:
        raise ValueError("references are empty")
    return 100.0 * sum(scores) / len(scores)


def final_answer(output: str) -> str:
    """The text after the last 'ANSWER:' marker. No marker means no answer: nothing is guessed out of free text."""
    found = re.findall(r"ANSWER\s*:\s*\**\s*([^\n*]+)", output or "", re.IGNORECASE)
    return normalise(found[-1]) if found else ""


def wilson(successes: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        raise ValueError("n must be positive")
    p = successes / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)
