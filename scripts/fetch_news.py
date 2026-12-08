#!/usr/bin/env python3
"""Descarga las fuentes RSS de feeds.json y genera news.json para la app.

Uso: python scripts/fetch_news.py [ruta_feeds.json] [ruta_salida.json]
Las fuentes que fallen se saltan y quedan anotadas en "sources" del JSON.
"""
import calendar
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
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
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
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
            source = feed["name"]
            # Google News añade " - Medio" al titular: lo separamos y usamos el medio real como fuente
            if "news.google.com" in feed["url"] and " - " in title:
                title, outlet = title.rsplit(" - ", 1)
                source = outlet.strip() or source
            d = entry_date(e)
            img = entry_image(e)
            if img and img.startswith("//"):
                img = "https:" + img
            items.append({
                "id": hashlib.sha1(link.encode()).hexdigest()[:12],
                "title": title,
                "summary": clean(e.get("summary") or e.get("description"), 280),
                "link": link,
                "source": source,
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


# ---------------- VULNERABILIDADES EXPLOTADAS (CISA KEV) ----------------
KEV_URLS = [
    "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json",
    "https://raw.githubusercontent.com/cisagov/kev-data/main/known_exploited_vulnerabilities.json",  # espejo oficial
]


def fetch_kev(limit=40):
    status = {"name": "CISA KEV", "category": "kev", "ok": False, "count": 0}
    last_err = None
    for url in KEV_URLS:
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
            r.raise_for_status()
            vulns = r.json()["vulnerabilities"]
            vulns.sort(key=lambda v: (v.get("dateAdded", ""), v.get("cveID", "")), reverse=True)
            out = []
            for v in vulns[:limit]:
                cve = v.get("cveID", "")
                out.append({
                    "id": "kev-" + cve,
                    "cve": cve,
                    "vendor": v.get("vendorProject", ""),
                    "product": v.get("product", ""),
                    "title": v.get("vulnerabilityName", cve),
                    "summary": clean(v.get("shortDescription"), 320),
                    "date": v.get("dateAdded") + "T12:00:00+00:00" if v.get("dateAdded") else None,
                    "due": v.get("dueDate"),
                    "ransomware": v.get("knownRansomwareCampaignUse") == "Known",
                    "link": f"https://nvd.nist.gov/vuln/detail/{cve}",
                    "source": "CISA KEV",
                    "category": "kev",
                    "lang": "en",
                })
            status.update(ok=True, count=len(out))
            return status, out
        except Exception as ex:
            last_err = f"{type(ex).__name__}: {ex}"[:160]
    status["error"] = last_err
    return status, []


# ---------------- PAPERS (arXiv) ----------------
# Se usa la API de arXiv (el RSS sale vacío los fines de semana).
ARXIV_CATS = {"cs.CR": "Seguridad y criptografía", "cs.NI": "Redes y telecomunicaciones"}


def fetch_arxiv(cat, label, limit=30):
    status = {"name": f"arXiv {cat} · {label}", "category": "papers", "ok": False, "count": 0}
    url = ("https://export.arxiv.org/api/query?search_query=cat:" + cat +
           f"&sortBy=submittedDate&sortOrder=descending&max_results={limit}")
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=40)
        r.raise_for_status()
        parsed = feedparser.parse(r.content)
        out = []
        for e in parsed.entries:
            link = e.get("link", "").replace("http://", "https://")
            authors = [a.get("name", "") for a in e.get("authors", [])]
            auth = ", ".join(authors[:3]) + (" et al." if len(authors) > 3 else "")
            d = entry_date(e)
            out.append({
                "id": "arx-" + hashlib.sha1(link.encode()).hexdigest()[:10],
                "title": clean(e.get("title")),
                "summary": clean(e.get("summary"), 420),
                "authors": auth,
                "link": link,
                "date": d.isoformat() if d else None,
                "source": "arXiv",
                "category": "papers",
                "subcat": cat,
                "sublabel": label,
                "lang": "en",
            })
        if not out:
            status["error"] = "sin entradas"
            return status, []
        status.update(ok=True, count=len(out))
        return status, out
    except Exception as ex:
        status["error"] = f"{type(ex).__name__}: {ex}"[:160]
        return status, []


# ---------------- TOP 5 DEL DÍA ----------------
# Importancia = cuántos medios distintos cubren la misma historia (señal principal)
#             + palabras clave de peso + lo reciente que es.
STOP = set("""
para como pero sobre entre desde hasta tras ante contra durante segun este esta estos estas
ese esa eso aquel muy mas menos todo toda todos todas otro otra otros otras puede pueden
tiene tienen hace hacer sera seran ser estan esta fue han hay sus una uno unos unas del los las
que con por sin cual cuando donde quien porque tambien solo ahora nuevo nueva nuevos nuevas
with from that this have will your about after into over more than what when where which their
they them were been being says said could would should just also than then here there new news
how why its it's our out up down off first last year years week today report reports update
""".split())
KEYWORDS = {
    # ciber
    "zero-day": 4, "0-day": 4, "zeroday": 4, "ransomware": 3, "exploit": 2, "exploited": 3,
    "explotada": 3, "vulnerabilidad": 2, "vulnerability": 2, "critical": 2, "critica": 2, "breach": 3,
    "brecha": 3, "filtracion": 3, "leak": 2, "hackeo": 3, "hacked": 3, "ciberataque": 3, "cyberattack": 3,
    "malware": 2, "apt": 2, "cve": 2, "patch": 1, "parche": 1, "backdoor": 3, "phishing": 1, "ddos": 2,
    # ia
    "openai": 2, "anthropic": 2, "gemini": 2, "chatgpt": 2, "claude": 2, "nvidia": 2, "llm": 1,
    "regulacion": 2, "regulation": 2, "ai act": 3, "modelo": 1, "model": 1, "launch": 1, "lanza": 1,
    # telecom
    "5g": 2, "6g": 2, "fibra": 1, "fiber": 1, "spectrum": 2, "espectro": 2, "telefonica": 2,
    "movistar": 2, "vodafone": 2, "orange": 1, "masorange": 2, "digi": 1, "starlink": 2,
    "merger": 3, "fusion": 3, "adquisicion": 3, "acquisition": 3, "cnmc": 2, "outage": 3, "caida": 2,
    # economía
    "bce": 3, "ecb": 3, "fed": 3, "tipos": 2, "rates": 2, "inflacion": 3, "inflation": 3, "ipc": 3,
    "aranceles": 3, "tariffs": 3, "recesion": 3, "recession": 3, "pib": 2, "gdp": 2, "ibex": 2,
    "paro": 2, "unemployment": 2, "bolsa": 1, "wall street": 2, "crash": 3, "desplome": 3,
}


def norm(s):
    s = s.lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    return s


# Equivalencias inglés→español para que la misma noticia en dos idiomas se agrupe
SYN = {
    "ecb": "bce", "fed": "fed", "rates": "tipos", "rate": "tipos", "interest": "interes",
    "inflation": "inflacion", "tariffs": "aranceles", "tariff": "aranceles", "recession": "recesion",
    "unemployment": "paro", "jobs": "empleo", "stocks": "bolsa", "markets": "bolsa", "oil": "petroleo",
    "vulnerability": "vulnerabilidad", "flaw": "vulnerabilidad", "flaws": "vulnerabilidad",
    "exploited": "explotada", "attack": "ataque", "attacks": "ataque", "breach": "brecha", "leak": "filtracion",
    "hackers": "hackers", "launches": "lanza", "launch": "lanza", "unveils": "presenta", "model": "modelo",
    "models": "modelo", "reasoning": "razonamiento", "law": "ley", "regulation": "regulacion",
    "merger": "fusion", "acquisition": "adquisicion", "spectrum": "espectro", "fiber": "fibra",
    "outage": "caida", "prices": "precios", "price": "precios", "patches": "parche", "patch": "parche",
    "fixes": "parche", "telefonica": "telefonica", "holds": "mantiene", "keeps": "mantiene",
}


def tokens(it):
    words = re.findall(r"[a-z0-9][a-z0-9\-\.]*[a-z0-9]|[a-z0-9]", norm(it["title"]))
    out = set()
    for w in words:
        if w in STOP:
            continue
        w = SYN.get(w, w)
        if len(w) >= 4 or any(ch.isdigit() for ch in w):  # "5g", "cve-2026-1234", "2027"
            out.add(w)
    return out


def kw_score(it):
    text = " " + norm(it["title"] + " " + it.get("summary", "")) + " "
    s = 0
    for k, w in KEYWORDS.items():
        if re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text):
            s += w
    return min(s, 6)


def pick_top(items, now, n=5, max_per_cat=2):
    for hours in (24, 48, 96):
        cand = [i for i in items if i["date"] and now - datetime.fromisoformat(i["date"]) <= timedelta(hours=hours)]
        if len(cand) >= n * 3:
            break
    if not cand:
        return []
    toks = [tokens(i) for i in cand]

    # agrupar titulares que hablan de lo mismo (union-find)
    parent = list(range(len(cand)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a in range(len(cand)):
        for b in range(a + 1, len(cand)):
            ta, tb = toks[a], toks[b]
            if not ta or not tb:
                continue
            inter = len(ta & tb)
            if inter >= 2 and inter / len(ta | tb) >= 0.25:
                parent[find(a)] = find(b)

    clusters = {}
    for idx in range(len(cand)):
        clusters.setdefault(find(idx), []).append(idx)

    scored = []
    for members in clusters.values():
        group = [cand[m] for m in members]
        sources = sorted({g["source"] for g in group})
        newest = max(datetime.fromisoformat(g["date"]) for g in group)
        age_h = (now - newest).total_seconds() / 3600
        recency = max(0.0, 2.0 - age_h / 12)          # 2 puntos si es de ahora, 0 a partir de 24 h
        kw = max(kw_score(g) for g in group)
        score = 4 * (len(sources) - 1) + kw + recency
        # representante: preferimos español, con resumen y con imagen
        rep = max(group, key=lambda g: (g["lang"] == "es", bool(g["summary"]), bool(g["image"]), g["date"]))
        scored.append((score, rep, sources))

    scored.sort(key=lambda x: x[0], reverse=True)
    top, per_cat = [], {}
    for score, rep, sources in scored:
        c = rep["category"]
        if per_cat.get(c, 0) >= max_per_cat:
            continue
        per_cat[c] = per_cat.get(c, 0) + 1
        top.append(dict(rep, rank=len(top) + 1, score=round(score, 1), coverage=sources))
        if len(top) == n:
            break
    return top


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

    top = pick_top(items, now)

    kev_status, kev = fetch_kev()
    papers, paper_status = [], []
    for i, (cat, label) in enumerate(ARXIV_CATS.items()):
        if i:
            time.sleep(3)  # arXiv pide no más de 1 petición cada 3 s
        st, its = fetch_arxiv(cat, label)
        paper_status.append(st)
        papers += its
    papers = list({p["id"]: p for p in reversed(papers)}.values())  # quita los que están en las dos categorías
    papers.sort(key=lambda x: x["date"] or "", reverse=True)

    out = {
        "updated": now.isoformat(),
        "sources": [s for s, _ in results] + [kev_status] + paper_status,
        "top": top,
        "items": final,
        "kev": kev,
        "papers": papers,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))

    ok = sum(1 for s, _ in results if s["ok"])
    print(f"{len(final)} noticias · {ok}/{len(results)} fuentes OK")
    for t in top:
        print(f"  TOP {t['rank']} [{t['score']}] ({len(t['coverage'])} fuentes) {t['category']}: {t['title'][:80]}")
    for s, _ in results:
        if not s["ok"]:
            print(f"  ✗ {s['name']}: {s.get('error')}")


if __name__ == "__main__":
    main()
