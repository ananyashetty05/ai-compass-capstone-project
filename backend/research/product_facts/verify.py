"""Re-read every official page cited in app/data/product_facts.json and check that each quoted text is still there.

    python research/product_facts/verify.py            # from backend/

A quote that has gone means the page changed (or varies by region): re-read the page and update the fact. The script changes nothing.
It sends only a generic client name, and does not try to get past a site that refuses automated readers.
"""
from __future__ import annotations

import html
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FACTS = Path(__file__).resolve().parents[2] / "app" / "data" / "product_facts.json"


def text_of(raw: str) -> str:
    if "<html" in raw[:3000].lower() or "<!doctype" in raw[:200].lower():
        raw = re.sub(r"(?is)<(script|style|svg|noscript)\b.*?</\1>", " ", raw)
        raw = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|section|br)>|<br\s*/?>", "\n", raw)
        raw = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return " ".join(raw.replace("\xa0", " ").split())


def fetch(url: str):
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "product-facts-fetcher", "Accept": "text/html,text/markdown,text/plain", "Accept-Language": "en-US"})
        with urllib.request.urlopen(request, timeout=40) as response:
            return url, text_of(response.read(4_000_000).decode("utf-8", "replace")), None
    except Exception as exc:
        return url, None, f"{type(exc).__name__} {getattr(exc, 'code', '')}".strip()


def claims(data: dict):
    for slug, entry in data["products"].items():
        for fact in entry["facts"]:
            yield slug, fact["field"], fact["url"], fact["quote"]
        for key in ("access_class", "data_handling"):
            if key in entry:
                yield slug, key, entry[key]["url"], entry[key]["quote"]


if __name__ == "__main__":
    data = json.loads(FACTS.read_text(encoding="utf-8"))
    wanted = list(claims(data))
    with ThreadPoolExecutor(8) as pool:
        pages = {url: (text, error) for url, text, error in pool.map(fetch, sorted({c[2] for c in wanted}))}
    failed = 0
    for slug, field, url, quote in wanted:
        text, error = pages[url]
        if text is None or " ".join(quote.split()) not in text:
            failed += 1
            print(f"CHECK  {slug:15} {field:14} {error or 'quote not found'}  {url}")
    print(f"{len(wanted) - failed} of {len(wanted)} quotes found on the live pages (facts read {data['retrieved']})")
    sys.exit(1 if failed else 0)
