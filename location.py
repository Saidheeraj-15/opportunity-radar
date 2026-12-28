"""Work out where an event is and whether it is online, and whether it should be shown."""
import json, re
import requests
from bs4 import BeautifulSoup

INDIA = ["india", "bengaluru", "bangalore", "hyderabad", "chennai", "mumbai", "delhi", "pune",
         "kolkata", "gandhinagar", "guwahati", "bhubaneswar", "vijayawada", "amaravati", "vizag",
         "visakhapatnam", "tirupati", "noida", "bhopal", "chandigarh", "thanjavur", "trivandrum"]
ONLINE = r"\b(online|virtual|webinar|remote|work from home)\b"
FORMAT = r"(in person \+ online|in person|hybrid|online|virtual)"


def _mode(s):
    s = s.lower()
    if "+" in s or s == "hybrid": return "Online + offline"
    return "Offline" if s == "in person" else "Online"


def _india(s):
    return any(re.search(rf"\b{w}\b", s.lower()) for w in INDIA)


def from_text(title, text="", url=""):
    """Best guess without any network call."""
    blob = f"{title} {text} {url.replace('-', ' ')}"
    mode = "Online" if re.search(ONLINE, blob, re.I) else ""
    if re.search(r"in person \+ online|\bhybrid\b", blob, re.I): mode = "Online + offline"
    india = True if _india(blob) else None
    return {"mode": mode or ("Offline" if india else ""), "place": "India" if india else "", "india": india}


def from_event_page(url):
    """semiconductorcalendar.com event pages list 'Location:' and 'Format:'."""
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (personal opportunity-radar)"}, timeout=25)
    r.raise_for_status()
    text = re.sub(r"\s+", " ", BeautifulSoup(r.text, "html.parser").get_text(" "))
    m = re.search(rf"Location\s*:\s*(.{{2,80}}?)\s*Format\s*:\s*{FORMAT}", text, re.I)
    if not m:
        return None
    place, mode = m.group(1).strip(), _mode(m.group(2))
    if place.lower() in ("online", "virtual"):
        return {"mode": "Online", "place": "", "india": None}
    return {"mode": mode, "place": place.replace("INDIA", "India"), "india": _india(place)}


def visible(item, rules):
    """India: anything with some relevance. Elsewhere: only a high fit, with a lower bar if you can join online."""
    if item.get("india"):
        return item["fit"] >= rules["india_min_fit"]
    online = item.get("mode", "").startswith("Online")
    return item["fit"] >= rules["abroad_online_min_fit" if online else "abroad_offline_min_fit"]
