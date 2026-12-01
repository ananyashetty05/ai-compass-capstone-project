"""Export the evidence the bridge needs from a registry into app/data/registry_snapshot.json (read-only on the database).

    python scripts/export_evidence_snapshot.py            # uses REGISTRY_DEV_DATABASE_URL from backend/.env, or DATABASE_URL if the first is unset

Keeps: the catalogue index, the models that are not retired or deprecated, the Epoch AI results on the three declared benchmarks that matched a catalogue model,
and the APIMODELS snapshot rows. Nothing else, and never a credential.
"""
import json
import sys
from datetime import date
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from dotenv import dotenv_values

from app.services.model_intel import apimodels_snapshot, epoch
from app.services.model_intel.store import RegistryStore

env = dotenv_values(BACKEND / ".env")
dsn = (env.get("REGISTRY_DEV_DATABASE_URL") or env.get("DATABASE_URL") or "").strip()
if not dsn:
    raise SystemExit("No database URL in backend/.env. Nothing was exported.")
store = RegistryStore(dsn)
catalogue = [{"key": e.canonical_key, "developer": e.developer_slug, "name": e.name, "offerings": list(e.offering_ids)} for e in store.catalog_index()]
declared = set(epoch.BENCHMARKS)
keep = []
for o in store.current_observations():
    obs = o["observation"]
    if o["source_id"] == epoch.SOURCE_ID and o["match_status"] == "matched" and obs.get("file") in declared:
        slim = {k: obs.get(k) for k in ("file", "benchmark", "model", "model_version", "setting", "score", "scale", "score_column", "stderr", "evaluated_at", "run_id", "run_by",
                                        "log_url", "random_baseline", "score_ceiling", "higher_is_better", "dataset_version", "superseded_by", "columns", "configuration") if k in obs}
        slim["columns"] = {}
        keep.append({"source_id": o["source_id"], "external_id": o["external_id"], "canonical_key": o["canonical_key"], "match_status": o["match_status"],
                     "match_basis": o["match_basis"], "name": o["name"], "developer": o.get("developer"), "observation": slim})
    elif o["source_id"] == apimodels_snapshot.SOURCE_ID:
        keep.append({"source_id": o["source_id"], "external_id": o["external_id"], "canonical_key": o["canonical_key"], "match_status": o["match_status"],
                     "match_basis": o["match_basis"], "name": o["name"], "developer": o.get("developer"), "observation": obs})
out = {"exported_at": date.today().isoformat(), "note": "Exported from the model registry; see scripts/export_evidence_snapshot.py", "catalogue": catalogue,
       "current_keys": sorted(store.current_model_keys()), "meta": store.catalog_meta(), "observations": keep}
target = BACKEND / "app" / "data" / "registry_snapshot.json"
target.write_text(json.dumps(out, separators=(",", ":"), default=str), encoding="utf-8")
print(f"wrote {target.name}: {len(catalogue)} catalogue entries, {len(keep)} observations, {target.stat().st_size // 1024} KB")
