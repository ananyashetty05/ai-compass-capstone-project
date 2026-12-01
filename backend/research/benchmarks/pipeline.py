"""The whole study, in order. Idempotent: valid downloads are not fetched again, and the same inputs give the same evidence files.

    python -m research.benchmarks.pipeline                 # download, verify, extract, reconcile, split, build evidence, audit, evaluate
    python -m research.benchmarks.pipeline --from extract  # start at a later step

The catalogue snapshot is NOT refreshed here (it needs a database): see `python -m research.benchmarks.catalogue --help`. Reconciliation uses the committed
snapshot, so a re-run is reproducible without any database or API key.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

STEPS = ["download", "extract", "reconcile", "splits", "build_evidence", "audit", "evaluate"]

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--from", dest="start", choices=STEPS, default="download")
    for step in STEPS[STEPS.index(parser.parse_args().start):]:
        print(f"── {step}", flush=True)
        if subprocess.run([sys.executable, "-m", f"research.benchmarks.{step}"]).returncode:
            raise SystemExit(f"{step} failed; later steps were not run")
