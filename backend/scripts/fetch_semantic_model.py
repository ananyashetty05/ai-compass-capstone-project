"""Download the small static-embedding model used by the optional semantic layer and save it INSIDE the project (no network is used at request time).

    pip install -r requirements-semantic.txt
    python scripts/fetch_semantic_model.py

Model: minishlab/potion-base-8M (MIT licence), about 30 MB. The directory app/data/semantic_model/ is git-ignored. Without it the semantic voter is simply absent and
the rules and the learned classifier decide alone.
"""
import sys
from pathlib import Path

DEST = Path(__file__).resolve().parents[1] / "app" / "data" / "semantic_model"


def main() -> int:
    from model2vec import StaticModel
    model = StaticModel.from_pretrained("minishlab/potion-base-8M")
    DEST.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(DEST))
    size = sum(f.stat().st_size for f in DEST.rglob("*") if f.is_file())
    print(f"saved {DEST} ({size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
