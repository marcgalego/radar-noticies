#!/usr/bin/env python3
"""Descarga las fuentes RSS de feeds.json y genera news.json para la app.

Uso: python scripts/fetch_news.py [ruta_feeds.json] [ruta_salida.json]
Las fuentes que fallen se saltan y quedan anotadas en "sources" del JSON.
"""
import hashlib
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from dateutil import parser as dateparser

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) RadarNoticias/1.0"
TAG_RE = re.compile(r"<[^>]+>")
SPACE_RE = re.compile(r"\s+")
IMG_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.I)


def clean(text, limit=None):
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    text = SPACE_RE.sub(" ", text).strip()
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "…"
    return text


def entry_date(e):
    for key in ("published_parsed", "updated_parsed"):
        t = e.get(key)
        if t:
            return datetime.fromtimestamp(time.mktime(t), tz=timezone.utc)
    for key in ("published", "updated", "dc_date"):
        raw = e.get(key)
        if raw:
            try:
                d = dateparser.parse(raw, fuzzy=True)
                return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            except (ValueError, OverflowError):
                pass
    return None


def entry_image(e):
    for key in ("media_thumbnail", "media_content"):
        for m in e.get(key) or []:
            url = m.get("url")
            if url and (key == "media_thumbnail" or "image" in (m.get("type") or "image") or m.get("medium") == "image"):
                return url
    for l in e.get("links") or []:
        if l.get("rel") == "enclosure" and (l.get("type") or "").startswith("image"):
            return l.get("href")
    raw = e.get("summary", "")
    if e.get("content"):
        raw += " ".join(c.get("value", "") for c in e["content"])
    m = IMG_RE.search(raw)
    return m.group(1) if m else None


def fetch(feed):
    status = {"name": feed["name"], "category": feed["category"], "ok": False, "count": 0}
    try:
        r = requests.get(feed["url"], headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
        parsed = feedparser.parse(r.content)
        if not parsed.entries:
            status["error"] = "sin entradas"
            return status, []
        items = []
        for e in parsed.entries:
            link = e.get("link")
            title = clean(e.get("title"))
            if not link or not title:
                continue
            d = entry_date(e)
            img = entry_image(e)
            if img and img.startswith("//"):
                img = "https:" + img
            items.append({
                "id": hashlib.sha1(link.encode()).hexdigest()[:12],
                "title": title,
                "summary": clean(e.get("summary") or e.get("description"), 280),
                "link": link,
                "source": feed["name"],
                "category": feed["category"],
                "lang": feed.get("lang", "en"),
                "date": d.isoformat() if d else None,
                "image": img if img and img.startswith("http") else None,
            })
        status.update(ok=True, count=len(items))
        return status, items
    except Exception as ex:  # una fuente rota no debe tumbar el resto
        status["error"] = f"{type(ex).__name__}: {ex}"[:160]
        return status, []


def main():
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else "feeds.json"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "news.json"
    with open(cfg_path, encoding="utf-8") as f:
        cfg = json.load(f)

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=cfg.get("max_age_days", 4))
    per_cat = cfg.get("max_per_category", 80)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, cfg["feeds"]))

    seen_links, seen_titles, items = set(), set(), []
    for _, feed_items in results:
        for it in feed_items:
            key_t = re.sub(r"\W+", "", it["title"].lower())[:80]
            if it["link"] in seen_links or key_t in seen_titles:
                continue
            if it["date"] and datetime.fromisoformat(it["date"]) < cutoff:
                continue
            if it["date"] and datetime.fromisoformat(it["date"]) > now + timedelta(hours=2):
                it["date"] = now.isoformat()  # fechas futuras erróneas
            seen_links.add(it["link"])
            seen_titles.add(key_t)
            items.append(it)

    items.sort(key=lambda x: x["date"] or "", reverse=True)
    counts, final = {}, []
    for it in items:
        c = it["category"]
        if counts.get(c, 0) < per_cat:
            counts[c] = counts.get(c, 0) + 1
            final.append(it)

    out = {
        "updated": now.isoformat(),
        "sources": [s for s, _ in results],
        "items": final,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

    ok = sum(1 for s, _ in results if s["ok"])
    print(f"{len(final)} noticias · {ok}/{len(results)} fuentes OK")
    for s, _ in results:
        if not s["ok"]:
            print(f"  ✗ {s['name']}: {s.get('error')}")


if __name__ == "__main__":
    main()
