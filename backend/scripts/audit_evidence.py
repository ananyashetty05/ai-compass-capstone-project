"""Evidence audit: every stored rankable value of every approved product, with its derivation, classified. Writes research/audit/*.json (no database writes).

    python scripts/audit_evidence.py before   # snapshot of what the router used BEFORE the audit rules were applied (kept for traceability)
    python scripts/audit_evidence.py after    # what the router uses now

Evidence classes (never mixed): EXACT (the source evaluates this exact product/model and metric), VARIANT (a named model variant of the product), PROXY (a related
but different product/model/configuration, or an aggregate of such), DESCRIPTIVE (official documentation, no measured score), UNKNOWN (nothing adequate found).
"""
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ["DATABASE_URL"] = ""                       # snapshot store only: never touches a database
os.environ["CATALOG_PERSISTENCE_ENABLED"] = "false"
os.environ.setdefault("JWT_SECRET", "audit-only-secret-not-used")

from app.core.config import settings  # noqa: E402

settings.POOL_SOURCE = "approved"
settings.REGISTRY_EVIDENCE_BRIDGE_ENABLED = True
settings.BENCHMARK_EVIDENCE_ENABLED = True

from app.services import model_registry  # noqa: E402
from app.services.routing_engine import scoring  # noqa: E402


def derivation(r) -> str:
    m = (r.method or "").lower()
    if "median of" in m or "lowest of" in m or "mean of" in m or "arithmetic mean" in m:
        return "aggregate of other models' results"
    return "single source value"


def main(tag: str) -> int:
    store = scoring.default_store()
    rows = []
    for m in model_registry.approved_models():
        for r in store.get(m.model_id, []):
            rows.append({"product": m.model_id, "name": m.model_name, "metric": r.metric, "scope": r.scope, "value": r.value, "unit": r.unit, "tier": r.tier, "date": r.date,
                         "source": r.source, "url": r.url, "method": r.method, "derivation": derivation(r), "evidence_class": getattr(r, "evidence_class", None)})
    out = BACKEND / "research" / "audit" / f"records_{tag}.json"
    out.write_text(json.dumps({"tag": tag, "count": len(rows), "records": rows}, indent=1, ensure_ascii=False))
    print(f"{tag}: {len(rows)} records for {len({r['product'] for r in rows})} products -> {out.relative_to(BACKEND)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "after"))
