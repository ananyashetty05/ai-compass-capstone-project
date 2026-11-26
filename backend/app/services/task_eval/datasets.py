"""Versioned datasets. Reasoning and image answers are COMPUTED (and recomputed by the tests), so a gold answer cannot be mistyped. A dataset's identity is the
SHA-256 of its canonical JSON; a changed case is a new hash and results from different hashes are never compared."""
from __future__ import annotations

import datetime as dt
import hashlib
import itertools
import json
import random
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, List

DIR = Path(__file__).resolve().parents[3] / "evaluation" / "datasets"
ANSWER_RULE = "Finish with a final line in exactly this form: ANSWER: <answer>"


def sha256(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


# ── reasoning (computed) ────────────────────────────────────────────────────
def reasoning_cases(seed: int = 20261127) -> List[Dict[str, Any]]:
    rng, out = random.Random(seed), []
    for _ in range(9):
        b, e, m = rng.randint(3, 19), rng.randint(40, 400), rng.randint(7, 97)
        out.append(("modular", f"What is the remainder when {b}^{e} is divided by {m}?", pow(b, e, m)))
    for _ in range(9):
        n, a, b = rng.randint(300, 3000), *rng.sample([3, 4, 5, 6, 7, 9, 11], 2)
        c = sum(1 for k in range(1, n + 1) if (k % a == 0) != (k % b == 0))
        out.append(("counting", f"How many integers from 1 to {n} are divisible by exactly one of {a} and {b}?", c))
    for _ in range(9):
        start = dt.date(2027, 1, 1) + dt.timedelta(days=rng.randint(0, 700))
        k = rng.randint(100, 5000)
        out.append(("calendar", f"{start.isoformat()} is a {start:%A}. What day of the week is {k} days later?", f"{start + dt.timedelta(days=k):%A}"))
    people = ["Asha", "Bala", "Chen", "Dev", "Esha"]
    while len(out) < 36:
        order = rng.sample(people, 5)
        pos = {p: i for i, p in enumerate(order)}
        clues, solutions = [], list(itertools.permutations(people))
        pairs = rng.sample(list(itertools.combinations(people, 2)), 10)
        for x, y in pairs:
            x, y = (x, y) if pos[x] < pos[y] else (y, x)
            clues.append((x, y))
            solutions = [s for s in solutions if s.index(x) < s.index(y)]
            if len(solutions) == 1:
                break
        if len(solutions) != 1:
            continue
        ask = rng.randint(0, 4)
        text = "Five people finished a race with no ties. " + " ".join(f"{x} finished before {y}." for x, y in clues)
        out.append(("ordering", f"{text} Who finished in position {ask + 1}?", solutions[0][ask]))
    return [{"id": f"r{i:02d}", "kind": k, "prompt": f"{p}\n{ANSWER_RULE}", "answer": str(a)} for i, (k, p, a) in enumerate(out, 1)]


# ── image understanding (rendered from a specification) ─────────────────────
COLOURS = {"red": (220, 30, 30), "green": (20, 150, 60), "blue": (30, 70, 220), "yellow": (240, 200, 20)}
SIDE = 256


def image_cases(seed: int = 20261127) -> List[Dict[str, Any]]:
    rng, out = random.Random(seed), []
    for i in range(1, 37):
        cells = rng.sample(range(16), rng.randint(6, 12))                     # 4x4 grid, so shapes never overlap
        shapes = [{"cell": c, "shape": rng.choice(["square", "circle"]), "colour": rng.choice(list(COLOURS))} for c in sorted(cells)]
        colour, shape = rng.choice(shapes)["colour"], rng.choice(["square", "circle"])
        if i % 3 == 0:
            q, a = f"How many {colour} shapes are in the image?", sum(s["colour"] == colour for s in shapes)
        elif i % 3 == 1:
            q, a = f"How many {shape}s are in the image?", sum(s["shape"] == shape for s in shapes)
        else:
            q, a = f"How many {colour} {shape}s are in the image?", sum(s["colour"] == colour and s["shape"] == shape for s in shapes)
        out.append({"id": f"i{i:02d}", "shapes": shapes, "prompt": f"{q} Reply with a number.\n{ANSWER_RULE}", "answer": str(a)})
    return out


def render_png(shapes: List[Dict[str, Any]]) -> bytes:
    px = [[(255, 255, 255)] * SIDE for _ in range(SIDE)]
    for s in shapes:
        cx, cy = (s["cell"] % 4) * 64 + 32, (s["cell"] // 4) * 64 + 32
        for y in range(cy - 22, cy + 23):
            for x in range(cx - 22, cx + 23):
                if s["shape"] == "square" or (x - cx) ** 2 + (y - cy) ** 2 <= 22 ** 2:
                    px[y][x] = COLOURS[s["colour"]]
    raw = b"".join(b"\x00" + bytes(v for p in row for v in p) for row in px)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", SIDE, SIDE, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


GENERATED = {"reasoning": reasoning_cases, "image_qa": image_cases}


def load(dataset_id: str, version: str = "v1") -> Dict[str, Any]:
    path = DIR / f"{dataset_id}.{version}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if dataset_id in GENERATED:
        data["cases"] = GENERATED[dataset_id](data["seed"])
    data["sha256"] = sha256({k: v for k, v in data.items() if k != "sha256"})
    return data
