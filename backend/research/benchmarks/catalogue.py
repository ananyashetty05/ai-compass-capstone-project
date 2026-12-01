"""A trimmed, committed snapshot of the model catalogue, so reconciliation can be reproduced without a database.

    python -m research.benchmarks.catalogue --from-entries export.json     # an export of the discovery view
    python -m research.benchmarks.catalogue --from-dev                     # read-only, from the development registry only

Kept per model: canonical key, names, publication state, exact provider offering ids, and the current standard-route list price (used only by the evaluation).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

GENERATED = Path(__file__).resolve().parent / "generated"
SNAPSHOT = GENERATED / "catalogue_snapshot.json"


def trim(entries, source: str) -> dict:
    models = [{"key": e["key"], "name": e["name"], "developer": e["developer"], "publication": e.get("publication"), "lifecycle": e.get("lifecycle"),
               "routing_candidate": bool(e.get("routing_candidate")), "offerings": sorted({(i["provider"], i["id"]) for i in e["model_ids"]}),
               "list_prices": {p["route_id"]: {"input_per_million": p["input_per_million"], "output_per_million": p["output_per_million"], "retrieved_at": p["retrieved_at"]}
                               for p in e.get("prices", []) if p["source"] == "openrouter" and p["route_kind"] == "standard" and p["route_id"] and not p["note"]
                               and p["input_per_million"] is not None and p["output_per_million"] is not None}}
              for e in entries if e["kind"] == "catalogue"]
    return {"taken_at": datetime.now(timezone.utc).isoformat(), "source": source, "models": sorted(models, key=lambda m: m["key"])}


def from_dev():
    """Reads the DEVELOPMENT registry through a connection forced to read-only. Refuses to run against the production URL."""
    import psycopg
    from dotenv import dotenv_values
    env = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
    url = env.get("REGISTRY_DEV_DATABASE_URL")
    if not url or url.split("@")[-1].split("/")[0] == str(env.get("DATABASE_URL", "")).split("@")[-1].split("/")[0]:
        raise SystemExit("REGISTRY_DEV_DATABASE_URL is missing or points at the same host as DATABASE_URL; refusing to read.")
    original = psycopg.Connection.connect.__func__

    def read_only(cls, *a, **k):
        c = original(cls, *a, **k)
        c.read_only = True
        return c
    psycopg.Connection.connect = classmethod(read_only)
    psycopg.connect = psycopg.Connection.connect
    from app.core.config import settings
    settings.DATABASE_URL, settings.CATALOG_PERSISTENCE_ENABLED, settings.REGISTRY_INTELLIGENCE_ENABLED = url, True, True
    from app.services.model_intel import discovery_view
    return trim(discovery_view.load(), "development registry, read-only")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--from-entries")
    group.add_argument("--from-dev", action="store_true")
    a = p.parse_args()
    snapshot = from_dev() if a.from_dev else trim(json.loads(Path(a.from_entries).read_text()), "export of the discovery view of the development registry")
    GENERATED.mkdir(exist_ok=True)
    SNAPSHOT.write_text(json.dumps(snapshot, separators=(",", ":")))
    print(f"catalogue snapshot: {len(snapshot['models'])} models, {sum(m['routing_candidate'] for m in snapshot['models'])} routing candidates")
