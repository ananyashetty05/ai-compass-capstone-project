"""Shared definitions: the normalised observation row, query identity and the query-level split.

A QUERY is identified by the SHA-256 of its normalised text, so the same question is recognised across files and datasets that format it identically.
Every model's outcome for a query therefore falls in one split. Prompts wrapped in different templates by different datasets hash differently; that limit
is reported, and an additional looser key (letters and digits only) is used to catch more cross-dataset repeats.
"""
from __future__ import annotations

import hashlib
import re

SPLIT_SEED = "aicompass-benchmarks-v1"
COLUMNS = ["dataset", "config", "benchmark", "protocol", "official_split", "query_hash", "loose_hash", "model", "score", "input_tokens", "output_tokens", "cost_usd",
           "latency_s", "run_date", "empty_response"]


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def query_hash(text: str) -> str:
    return hashlib.sha256(normalise(text).encode("utf-8", "replace")).hexdigest()[:32]


def loose_hash(text: str) -> str:
    return hashlib.sha256(re.sub(r"[^a-z0-9]", "", normalise(text)).encode()).hexdigest()[:32]


def hash_split(qhash: str, seed: str = SPLIT_SEED) -> str:
    """'evidence' or 'heldout', from the query alone: independent of any model's result."""
    return "evidence" if int(hashlib.sha256(f"{seed}:{qhash}".encode()).hexdigest()[:8], 16) % 2 == 0 else "heldout"
