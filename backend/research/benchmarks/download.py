"""Fetch the pinned datasets over HTTPS: resumable, checksum-verified, idempotent. No credentials are sent.

    python -m research.benchmarks.download [dataset ...]

Downloaded files are untrusted data: this script only stores and hashes them; it never executes or deserialises them.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import urllib.request
from datetime import datetime, timezone

from research.benchmarks.manifest import DATASETS, HF, RAW

AGENT = {"User-Agent": "benchmark-downloader"}
FREE_SPACE_MARGIN = 10 * 1024 ** 3


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def listing(repo: str, revision: str) -> dict:
    url = f"https://huggingface.co/api/datasets/{repo}/revision/{revision}?blobs=true"
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
        data = json.load(r)
    return {"sha": data["sha"], "files": {s["rfilename"]: {"size": s.get("size"), "sha256": (s.get("lfs") or {}).get("sha256")} for s in data["siblings"]}}


def fetch(url: str, dest, size: int) -> None:
    part = dest.with_name(dest.name + ".part")
    for attempt in range(5):
        have = part.stat().st_size if part.exists() else 0
        if have >= size > 0:
            break
        headers = dict(AGENT, **({"Range": f"bytes={have}-"} if have else {}))
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120) as r:
                mode = "ab" if have and r.status == 206 else "wb"          # a server that ignores Range restarts the file
                with open(part, mode) as out:
                    shutil.copyfileobj(r, out, 1 << 20)
            if part.stat().st_size >= size:
                break
        except Exception as exc:                                              # resumed from the bytes already written
            print(f"    retry {attempt + 1}: {type(exc).__name__}", flush=True)
    part.replace(dest)


def download(name: str) -> dict:
    spec = DATASETS[name]
    remote = listing(spec["repo"], spec["revision"])
    wanted = [f for f in remote["files"] if f != ".gitattributes"] if spec["files"] == "all" else spec["files"]
    folder = RAW / name
    folder.mkdir(parents=True, exist_ok=True)
    record_path = folder / "_download.json"
    old = json.loads(record_path.read_text()) if record_path.exists() else {"files": {}}
    need = sum(remote["files"][f]["size"] or 0 for f in wanted if not (folder / f).exists())
    free = shutil.disk_usage(folder).free
    if need + FREE_SPACE_MARGIN > free:
        raise SystemExit(f"{name}: needs {need / 1e9:.1f} GB plus a safety margin; only {free / 1e9:.1f} GB free. Nothing downloaded.")
    files = {}
    for path in wanted:
        meta, dest = remote["files"][path], folder / path
        if ".." in path or path.startswith("/"):
            raise SystemExit(f"unsafe file name from the host: {path!r}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        previous = old["files"].get(path, {})
        expected = meta["sha256"] or previous.get("sha256")
        reused = dest.exists() and dest.stat().st_size == meta["size"] and (expected is None or sha256(dest) == expected)
        if not reused:
            print(f"  {name}: {path} ({(meta['size'] or 0) / 1e6:.1f} MB)", flush=True)
            fetch(HF.format(repo=spec["repo"], revision=spec["revision"], path=path), dest, meta["size"] or 0)
        digest = sha256(dest)
        if dest.stat().st_size != meta["size"] or (expected and digest != expected):
            dest.rename(dest.with_name(dest.name + ".corrupt"))
            raise SystemExit(f"{name}: {path} failed the integrity check; kept as .corrupt")
        files[path] = {"size": meta["size"], "sha256": digest, "host_checksum": meta["sha256"], "verified_against": "host checksum" if meta["sha256"] else "size, then own checksum",
                       "retrieved_at": previous.get("retrieved_at") if reused and previous else datetime.now(timezone.utc).isoformat(), "url": HF.format(repo=spec["repo"], revision=spec["revision"], path=path)}
    for path in (code := spec.get("code_files") or {}).get("paths", []):          # pinned by commit; checksummed on first retrieval
        dest, url = folder / "authors_code" / path, f"https://raw.githubusercontent.com/{code['repo']}/{code['commit']}/{path}"
        key = f"authors_code/{path}"
        previous = old["files"].get(key, {})
        if not (dest.exists() and previous and sha256(dest) == previous["sha256"]):
            dest.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=60) as r:
                dest.write_bytes(r.read())
            if previous and sha256(dest) != previous["sha256"]:
                raise SystemExit(f"{name}: {key} no longer matches the recorded checksum")
            previous = {}
        files[key] = {"size": dest.stat().st_size, "sha256": sha256(dest), "host_checksum": None, "verified_against": "pinned commit, then own checksum",
                      "retrieved_at": previous.get("retrieved_at") or datetime.now(timezone.utc).isoformat(), "url": url}
    record = {"dataset": name, "repo": spec["repo"], "revision": remote["sha"], "pinned": spec["revision"], "data_license": spec["data_license"], "excluded": spec["excluded"], "files": files}
    record_path.write_text(json.dumps(record, indent=2))
    return record


if __name__ == "__main__":
    for chosen in sys.argv[1:] or list(DATASETS):
        r = download(chosen)
        print(f"{chosen}: {len(r['files'])} files verified, {sum(f['size'] for f in r['files'].values()) / 1e6:.1f} MB, revision {r['revision'][:12]}", flush=True)
