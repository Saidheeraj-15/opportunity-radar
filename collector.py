"""Collect opportunities, score them, and write docs/data/items.json."""
import argparse, hashlib, json, os, re, sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs, parse_qsl, urlencode, urlunparse

import requests, yaml, feedparser
from bs4 import BeautifulSoup
from scoring import passes_gate, score, with_overrides, MONTHS, PROFILE
from location import from_text, from_event_page, visible

ROOT = Path(__file__).parent
UA = {"User-Agent": "Mozilla/5.0 (personal opportunity-radar)"}


def text_of(html):
    return re.sub(r"\s+", " ", BeautifulSoup(html or "", "html.parser").get_text(" ")).strip()


def unwrap(url):  # Google Alerts wraps links in a redirect
    q = parse_qs(urlparse(url).query)
    return q["url"][0] if "url" in q else url


def from_rss(src):
    feed = feedparser.parse(src["url"], request_headers=UA)
    if feed.bozo and not feed.entries:
        raise RuntimeError("feed unreadable")
    for e in feed.entries:
        yield {"title": text_of(e.get("title")), "url": unwrap(e.get("link", "")),
               "text": text_of(e.get("summary"))}


def from_links(src):
    r = requests.get(src["url"], headers=UA, timeout=25)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    seen = set()
    for a in soup.find_all("a", href=True):
        title = a.get_text(" ", strip=True)
        if len(title) < 6:
            continue
        url = urljoin(src["url"], a["href"])
        if url in seen or url.startswith("javascript"):
            continue
        seen.add(url)
        row = a.find_parent(["tr", "li", "article", "div"])
        ctx = row.get_text(" ", strip=True)[:600] if row else title
        if row is not None and row.name == "tr":  # WikiCFP: details sit in the next row
            nxt = row.find_next_sibling("tr")
            ctx += " " + (nxt.get_text(" ", strip=True)[:300] if nxt else "")
        yield {"title": title, "url": url, "text": ctx}


def clean_url(url):
    """Drop utm_* tracking so the same page from two sources counts once."""
    u = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(u.query) if not k.startswith("utm_")]
    return urlunparse(u._replace(query=urlencode(q), fragment=""))


RANGE = re.compile(rf"(\d{{1,2}}\s+(?:{MONTHS})[a-z]*\s+\d{{4}})\s*[-\u2013]\s*(\d{{1,2}}\s+(?:{MONTHS})[a-z]*\s+\d{{4}})", re.I)
SINGLE = re.compile(rf"\d{{1,2}}\s+(?:{MONTHS})[a-z]*\s+\d{{4}}", re.I)


def event_dates(text):
    from dateutil import parser as dp
    m = RANGE.search(text)
    try:
        if m:
            return dp.parse(m.group(1)).date(), dp.parse(m.group(2)).date()
        m = SINGLE.search(text)
        if m:
            d = dp.parse(m.group(0)).date()
            return d, d
    except Exception:
        pass
    return None, None


def from_calendar(src):
    """semiconductorcalendar.com listing: one card per event with a heading link to the official page."""
    base = src["url"]
    for n in range(1, int(src.get("pages", 1)) + 1):
        url = base if n == 1 else f"{base.rstrip('/')}/page/{n}/"
        try:
            r = requests.get(url, headers=UA, timeout=25)
            r.raise_for_status()
        except Exception:
            if n == 1:
                raise
            break
        soup = BeautifulSoup(r.text, "html.parser")
        for h in soup.find_all(["h3", "h2"]):
            a = h.find("a", href=True)
            if not a:
                continue
            card, parent = h, h.parent
            while parent is not None and parent.name not in ("body", "main", "html", "ul", "ol") \
                    and len(parent.find_all(["h3", "h2"])) == 1:
                card, parent = parent, parent.parent
            text = card.get_text(" ", strip=True)
            start, end = event_dates(text)
            if not start:
                continue
            today = date.today()
            if end < today:
                continue
            yield {"title": a.get_text(" ", strip=True), "url": urljoin(url, a["href"]), "text": text[:700],
                   "deadline": (start if start >= today else end).isoformat(),
                   "date_label": "Starts" if start >= today else "Ends"}


FETCHERS = {"rss": from_rss, "links": from_links, "calendar": from_calendar}


def is_listing_page(url):
    """Category/search pages that the link scraper mistakes for opportunities."""
    if "internshala.com" in url: return "/internship/detail/" not in url
    if "wikicfp.com" in url: return "event.showcfp" not in url
    return False


def add_location(item, pinned):
    """Fill mode/place/india. Event pages are read once, then remembered."""
    if pinned.get("mode"):
        item.update(mode=pinned["mode"], place=pinned.get("place", ""), india=pinned.get("india"))
        return
    if item.get("loc_checked"):
        return
    item.update(from_text(item["title"], pinned.get("text", ""), item["url"]))
    if "semiconductorcalendar.com/events/" in item["url"]:
        try:
            found = from_event_page(item["url"])
        except Exception:
            return  # try again next run
        if found:
            item.update(found, loc_checked=True)


def demo_candidates():
    yield "internship", "Demo", {"title": "TCAD Simulation Intern: Wide Bandgap Power Devices",
        "url": "https://example.com/1", "text": "Silvaco TCAD, Ga2O3 Schottky diodes. Stipend. Apply by 20 Dec 2026. Hyderabad."}
    yield "internship", "Demo", {"title": "Research Intern, Micron Process Integration",
        "url": "https://example.com/2", "text": "Semiconductor process integration. M.Tech preferred, CGPA 8 and above, publication. Deadline 5 Jan 2027."}
    yield "internship", "Demo", {"title": "Web Developer Intern at a chip startup",
        "url": "https://example.com/3", "text": "Semiconductor marketing site. Web developer role."}
    yield "conference", "Demo", {"title": "Workshop on Power Semiconductor Devices (online, free)",
        "url": "https://example.com/4", "text": "Free webinar on SiC and GaN power device basics. Online. Register by 12 Dec 2026."}
    yield "conference", "Demo", {"title": "IEEE Symposium on VLSI and Microelectronics",
        "url": "https://example.com/5", "text": "Call for papers. Paper submission deadline Jan 15, 2027. Registration fee applies. Bengaluru."}
    yield "internship", "Demo", {"title": "Cooking contest", "url": "https://example.com/6", "text": "Not relevant"}


def pinned_items():
    path = ROOT / "pinned.yaml"
    if not path.exists():
        return
    for p in yaml.safe_load(path.read_text()).get("items", []):
        d = p.get("deadline")
        yield p["kind"], "Pinned (hand-checked)", {
            "title": p["title"], "url": p["url"], "text": p.get("text", ""), "pinned": True,
            "deadline": d.isoformat() if hasattr(d, "isoformat") else d,
            "date_label": "Starts" if p["kind"] == "conference" else "Due",
            "mode": p.get("mode"), "place": p.get("place", ""), "india": p.get("india"),
            "fit": p.get("fit"), "difficulty": p.get("difficulty"), "note": p.get("note", "")}


def candidates(sources, status):
    for src in sources:
        if "PASTE_" in src["url"]:
            continue
        try:
            n = 0
            for item in FETCHERS[src["type"]](src):
                n += 1
                yield src["kind"], src["name"], item
            status[src["name"]] = {"ok": True, "seen": n}
        except Exception as ex:
            status[src["name"]] = {"ok": False, "error": str(ex)[:120]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "docs" / "data" / "items.json"))
    args = ap.parse_args()
    out = Path(args.out)
    existing = {}
    if out.exists():
        old = json.loads(out.read_text())
        existing = {i["id"]: i for i in old.get("items", [])}

    status, today = {}, date.today()
    if args.demo:
        stream = demo_candidates()
    else:
        sources = yaml.safe_load(Path(os.environ.get("SOURCES_FILE", ROOT / "sources.yaml")).read_text())["sources"]
        stream = candidates(sources, status)

    from itertools import chain
    if not args.demo:
        stream = chain(stream, pinned_items())  # pinned last, so its hand-set values win
    for kind, srcname, it in stream:
        if not it["url"]:
            continue
        if not it.get("pinned") and not passes_gate(f"{it['title']} {it['text']}"):
            continue
        it["url"] = clean_url(it["url"])
        iid = hashlib.sha1(it["url"].encode()).hexdigest()[:12]
        s = score(it["title"], it["text"], kind)
        if it.get("deadline"):
            s["deadline"] = it["deadline"]
        s = with_overrides(s, kind, it.get("fit"), it.get("difficulty"))
        prev = existing.get(iid, {})
        existing[iid] = {**prev, "id": iid, "kind": kind, "source": srcname,
                         "date_label": it.get("date_label", "Due" if kind == "internship" else "Starts"),
                         "note": it.get("note", ""),
                         "title": it["title"][:160], "url": it["url"], **s,
                         "first_seen": prev.get("first_seen", today.isoformat()),
                         "last_seen": today.isoformat(), "notified": prev.get("notified", False)}
        add_location(existing[iid], it)

    keep = []
    for i in existing.values():
        if i["deadline"] and date.fromisoformat(i["deadline"]) < today:
            continue  # expired
        if (today - date.fromisoformat(i["last_seen"])).days > 45:
            continue  # gone from sources
        if is_listing_page(i["url"]):
            continue
        if "mode" not in i or not i.get("loc_checked") and "semiconductorcalendar.com/events/" in i["url"]:
            add_location(i, {})  # items saved before locations existed
        i["show"] = i["source"].startswith("Pinned") or visible(i, PROFILE)
        keep.append(i)
    keep.sort(key=lambda i: -i["priority"])

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                               "sources": status, "items": keep}, indent=1))
    print(f"{len(keep)} items saved; failed sources: {[k for k, v in status.items() if not v['ok']]}")


if __name__ == "__main__":
    main()
