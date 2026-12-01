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

    def current_model_keys(self) -> Set[str]:
        return set(_load()["current_keys"])

    def current_observations(self) -> List[Dict[str, Any]]:
        return list(_load()["observations"])

    def current_benchmarks(self) -> List[Dict[str, Any]]:
        return []

    @property
    def exported_at(self) -> str:
        return _load()["exported_at"]
