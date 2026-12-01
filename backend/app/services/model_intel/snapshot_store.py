"""A read-only stand-in for the registry store, backed by the committed file ``data/registry_snapshot.json``.

Used only when the live registry has no evidence observations (for example a deployment whose database never received the Epoch AI and APIMODELS imports, or a
database that cannot be reached). It carries exactly what the evidence bridge needs: the catalogue index, the models that are still current, the Epoch AI results
on the three declared benchmarks and the APIMODELS snapshot rows. The file is exported from the registry by ``scripts/export_evidence_snapshot.py``, is dated,
and is never written at run time. It adds no algorithm: the same bridge code turns it into evidence records.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Set

from app.services.model_intel import normalize as N

PATH = Path(__file__).resolve().parents[2] / "data" / "registry_snapshot.json"


@lru_cache(maxsize=1)
def _load() -> Dict[str, Any]:
    return json.loads(PATH.read_text(encoding="utf-8"))


def exists() -> bool:
    return PATH.is_file()


class SnapshotStore:
    def catalog_index(self) -> List[N.CatalogEntry]:
        return [N.CatalogEntry(e["key"], e["developer"], e["name"], tuple(e["offerings"])) for e in _load()["catalogue"]]

    def catalog_meta(self) -> Dict[str, Dict[str, Any]]:
        return dict(_load().get("meta", {}))

    def current_model_keys(self) -> Set[str]:
        return set(_load()["current_keys"])

    def current_observations(self) -> List[Dict[str, Any]]:
        return list(_load()["observations"])

    def current_benchmarks(self) -> List[Dict[str, Any]]:
        return []

    @property
    def exported_at(self) -> str:
        return _load()["exported_at"]


class HybridStore:
    """The live catalogue (what this deployment actually serves) plus the committed snapshot's catalogue and observations. A live entry wins over the snapshot's for the same key,
    so a model the snapshot never saw still gets its own ids and metadata, while the evidence observations come from the snapshot."""

    def __init__(self, live: Any):
        self.live, self.snap = live, SnapshotStore()

    def catalog_index(self) -> List[N.CatalogEntry]:
        merged = {e.canonical_key: e for e in self.snap.catalog_index()}
        merged.update({e.canonical_key: e for e in self.live.catalog_index()})
        return list(merged.values())

    def catalog_meta(self) -> Dict[str, Dict[str, Any]]:
        return {**self.snap.catalog_meta(), **self.live.catalog_meta()}

    def current_model_keys(self) -> Set[str]:
        return self.snap.current_model_keys() | self.live.current_model_keys()

    def current_observations(self) -> List[Dict[str, Any]]:
        return self.snap.current_observations()

    def current_benchmarks(self) -> List[Dict[str, Any]]:
        return []
