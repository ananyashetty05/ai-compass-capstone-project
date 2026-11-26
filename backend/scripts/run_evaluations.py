"""Run task evaluations for registry model variants and record the results on the DEVELOPMENT database.

    python scripts/run_evaluations.py                                  # every verified variant x applicable task; spends nothing
    python scripts/run_evaluations.py --task reasoning --model openai:gpt-6.2-sol --budget-usd 0.50     # authorises paid OpenRouter requests up to that amount per run
    python scripts/run_evaluations.py --task reasoning --model KEY --import outputs.json                # score real outputs produced elsewhere
    python scripts/run_evaluations.py --dry-run                        # show what would run; writes nothing

What cannot run is recorded as 'pending' with the reason and no value. Results are published as benchmark records only when a run covers every case.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "scripts")]

from app.core.config import settings  # noqa: E402
from app.services.model_intel import capability_registry as CR  # noqa: E402
from app.services.task_eval import runner, store as eval_store  # noqa: E402


def plan_runs(registry_store, catalog_state, tasks, only_model=None):
    """(task, canonical_key, offerings, candidate) for every published variant holding the task's capability at a verified level (and the task's language)."""
    from app.services.catalog.registry import to_metadata
    caps = CR.resolve(registry_store.capability_rows(), registry_store.language_rows())
    offers: dict = {}
    for o in catalog_state.offerings.values():
        offers.setdefault(o.canonical_key, []).append(o)
    for task in tasks:
        capability, language = runner.TASKS[task][0], runner.LANGUAGE.get(task)
        for key in sorted(caps):
            rec, model = caps[key].get(capability), catalog_state.models.get(key)
            if (only_model and key != only_model) or not model or model.publication != "published":
                continue
            if not rec or rec["status"] != "supported" or rec["verification"] not in CR.VERIFIED:
                continue
            if language and not any(language in rec["languages"][d] for d in ("input", "output")):
                continue
            view = to_metadata(model, offers.get(key, []), catalog_state)
            official = next((o for o in offers.get(key, []) if o.authority == "official_documentation"), None)
            if official:
                view.model_id, view.provider = official.offering_model_id, official.provider
            yield task, key, [{"provider": o.provider, "model_id": o.offering_model_id} for o in offers.get(key, [])], view


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", choices=sorted(runner.TASKS), action="append")
    ap.add_argument("--model")
    ap.add_argument("--budget-usd", type=float, default=0.0)
    ap.add_argument("--import", dest="imported")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if args.imported and not (args.model and args.task and len(args.task) == 1):
        ap.error("--import needs exactly one --task and a --model")
    from dotenv import dotenv_values
    from registry_sync import dev_dsn
    dsn = dev_dsn((os.environ.get("REGISTRY_DEV_DATABASE_URL") or dotenv_values(BACKEND / ".env").get("REGISTRY_DEV_DATABASE_URL") or "").strip(), settings.DATABASE_URL)
    from app.services.catalog.store import PgStore
    from app.services.model_intel.store import RegistryStore
    registry_store, state = RegistryStore(dsn), PgStore(dsn).load()
    allowance_cache: dict = {}

    def allowance():
        if "v" not in allowance_cache:
            allowance_cache["v"] = runner.openrouter_allowance()
        return allowance_cache["v"]
    summary: Counter = Counter()
    for task, key, offerings, view in plan_runs(registry_store, state, args.task or sorted(runner.TASKS), args.model):
        if args.imported:
            executor, reason = runner.imported_executor(json.loads(Path(args.imported).read_text(encoding="utf-8"))), None
        else:
            executor, reason = runner.choose_executor(task, view, offerings, args.budget_usd, allowance)
        if args.dry_run:
            print(f"{task:12} {key:34} {'would run via ' + executor.name if executor else 'pending: ' + reason}")
            continue
        run = runner.evaluate(task, key, view.model_id, executor, reason)
        stored = eval_store.record(registry_store, run)
        summary[run["status"]] += 1
        print(f"{task:12} {key:34} {run['status']:10} {run['metrics'] or run['reason']}{'' if stored else ' (unchanged; not stored again)'}")
    if not args.dry_run:
        print(json.dumps({"runs": dict(summary)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
