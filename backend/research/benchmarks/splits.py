"""Query-level partitions. Every model's outcome for a query lands in the same partition.

    python -m research.benchmarks.splits

xRouteBench publishes official train/test splits: train is the EVIDENCE partition, anything else is HELD OUT. The other datasets publish no routing split,
so a seeded hash of the query text decides. Evaluation additionally removes every query that contributed to evidence, under either query key and from any
dataset, so a question that informed the evidence can never score it.
"""
from __future__ import annotations

import hashlib
import json

import pandas as pd

from research.benchmarks.common import SPLIT_SEED, hash_split
from research.benchmarks.manifest import DATASETS, PROCESSED

OFFICIAL = {"xroutebench"}


def partition(obs: pd.DataFrame, dataset: str) -> pd.Series:
    if dataset in OFFICIAL:
        return obs.official_split.map(lambda s: "evidence" if s == "train" else "heldout")
    lookup = {q: hash_split(q) for q in obs.query_hash.unique()}
    return obs.query_hash.map(lookup)


def load(dataset: str) -> pd.DataFrame:
    obs = pd.read_parquet(PROCESSED / "observations" / f"{dataset}.parquet")
    obs["partition"] = partition(obs, dataset)
    return obs


def digest(values) -> str:
    return hashlib.sha256("\n".join(sorted(set(values))).encode()).hexdigest()


def report() -> dict:
    out = {"seed": SPLIT_SEED, "datasets": {}}
    for dataset in DATASETS:
        obs = load(dataset)
        sets = {p: set(obs[obs.partition == p].query_hash) for p in ("evidence", "heldout")}
        both = sets["evidence"] & sets["heldout"]
        if both:                     # a question the source itself placed in both: it is evidence-side only and evaluation will drop it
            print(f"  {dataset}: {len(both)} queries occur in both partitions; evaluation excludes them")
        out["datasets"][dataset] = {"rule": "official train/test split" if dataset in OFFICIAL else f"sha256(seed:query_hash) parity, seed {SPLIT_SEED}",
                                    "queries": {p: len(s) for p, s in sets.items()}, "ids_sha256": {p: digest(s) for p, s in sets.items()}, "in_both_partitions": len(both)}
    (PROCESSED / "splits.json").write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    print(json.dumps(report(), indent=1))
