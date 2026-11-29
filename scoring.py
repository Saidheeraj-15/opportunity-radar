"""Rule-based fit + difficulty scoring. Estimates, not predictions."""
import re
from datetime import date, datetime
from pathlib import Path
import yaml
from dateutil import parser as dparse

PROFILE = yaml.safe_load((Path(__file__).parent / "profile.yaml").read_text())

TOP_ORGS = ["iit", "iisc", "iiser", "iiit", "nus", "mit", "stanford", "eth ", "daad",
            "micron", "infineon", "intel", "texas instruments", "nxp", "qualcomm",
            "synopsys", "cadence", "applied materials", "lam research", "kla", "samsung",
            "tsmc", "analog devices", "amd", "nvidia", "globalfoundries", "renesas"]
MID_ORGS = ["tata electronics", "ieee", "iesa", "isro", "drdo", "cdac", "c-dac", "sitar", "bel "]
EASY_WORDS = ["workshop", "webinar", "bootcamp", "training", "beginner", "fresher",
              "no experience", "1st year", "first year", "free"]
MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
DATE_PATTERNS = [
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})[a-z]*\.?,?\s+(\d{{4}})",
    rf"\b({MONTHS})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})",
    r"\b(\d{4})-(\d{2})-(\d{2})\b",
]
DEADLINE_CUES = ["deadline", "apply by", "last date", "submission", "due", "closes", "register by", "abstract"]


def norm(text):
    """lowercase, treat hyphens as spaces, and flatten subscripts (Ga2O3 / Ga₂O₃, wide-bandgap)."""
    return text.lower().replace("-", " ").translate(str.maketrans("₂₃", "23"))


def has(text, kw):
    # short keywords (gan, sic) must match whole words; longer ones also match plurals
    tail = r"(?![a-z0-9])" if len(kw) <= 4 else ""
    return re.search(rf"(?<![a-z0-9]){re.escape(kw)}{tail}", text) is not None


def passes_gate(text):
    t = norm(text)
    return any(k in t for k in PROFILE["gate"])


def fit_score(text):
    t = norm(text)
    s = sum(w for k, w in PROFILE["fit"].items() if has(t, k))
    s += sum(w for k, w in PROFILE["off_profile"].items() if has(t, k))
    return max(0, min(100, s))


def find_deadline(text):
    """Best-effort: prefer a date near a deadline cue, else the earliest future date."""
    found = []
    for pat in DATE_PATTERNS:
        for m in re.finditer(pat, text, flags=re.I):
            try:
                d = dparse.parse(m.group(0)).date()
            except Exception:
                continue
            ctx = text[max(0, m.start() - 60):m.start()].lower()
            found.append((any(c in ctx for c in DEADLINE_CUES), d))
    today = date.today()
    future = [(cue, d) for cue, d in found if d >= today]
    if not future:
        return None, bool(found)  # (deadline, had_only_past_dates)
    cued = [d for cue, d in future if cue]
    return (min(cued) if cued else min(d for _, d in future)), False


def where(text):
    t = norm(text)
    if any(has(t, p) for p in PROFILE["local_places"]):
        return "Local"
    if any(w in t for w in ["virtual", "online", "remote", "webinar"]):
        return "Online"
    return ""


def difficulty_score(text, kind):
    t = norm(text)
    s = 40 if kind == "internship" else 30
    if any(o in t for o in TOP_ORGS): s += 20
    elif any(o in t for o in MID_ORGS): s += 8
    if any(w in t for w in ["international", "abroad", "global"]): s += 8
    if any(w in t for w in ["phd", "ph.d", "publication", "published paper"]): s += 12
    if any(w in t for w in ["m.tech", "master", "postgraduate"]): s += 10
    if re.search(r"cgpa\s*(of|>=|above|minimum)?\s*(8|9)", t): s += 10
    if any(w in t for w in ["prior experience", "experience in", "proficiency"]): s += 6
    if any(w in t for w in ["stipend", "paid"]) and kind == "internship": s += 5
    if kind == "conference":
        if any(w in t for w in ["call for papers", "cfp", "paper submission", "submit your paper"]): s += 20
        if any(w in t for w in ["registration fee", "fees"]): s += 5
    if any(has(t, w) for w in EASY_WORDS): s -= 12
    return max(0, min(100, s))


def difficulty_label(d):
    return "Easy" if d < 30 else "Medium" if d < 50 else "Hard" if d < 70 else "Very hard"


def verdict(fit, diff, kind):
    go = "Apply now" if kind == "internship" else "Attend"
    if fit >= 60 and diff < 50: return go
    if fit >= 60: return "Stretch"
    if fit >= 30 and diff < 50: return "Maybe"
    if fit >= 40: return "Long shot"
    return "Low priority"


def worth(fit, diff):
    """How worth the effort is it? Fit counts most, ease counts some. Keep in sync with worthOf() in docs/index.html."""
    w = round(0.65 * fit + 0.35 * (100 - diff))
    label = "Strong" if w >= 60 else "Decent" if w >= 48 else "Marginal" if w >= 38 else "Skip"
    return w, label


def priority(fit, diff, deadline):
    p = fit - 0.4 * diff
    if deadline:
        days = (deadline - date.today()).days
        if days <= 7: p += 12
        elif days <= 21: p += 6
    return round(p, 1)


def with_overrides(res, kind, fit=None, difficulty=None):
    """Hand-set fit/difficulty (used for pinned items) and recompute the labels."""
    if fit is not None: res["fit"] = int(fit)
    if difficulty is not None:
        res["difficulty"] = int(difficulty)
        res["difficulty_label"] = difficulty_label(res["difficulty"])
    res["verdict"] = verdict(res["fit"], res["difficulty"], kind)
    dl = date.fromisoformat(res["deadline"]) if res["deadline"] else None
    res["priority"] = priority(res["fit"], res["difficulty"], dl)
    res["worth"], res["worth_label"] = worth(res["fit"], res["difficulty"])
    return res


def score(title, text, kind):
    blob = f"{title}. {text}"
    fit = fit_score(blob)
    place = where(blob)
    if place == "Local" and kind != "internship":
        fit = min(100, fit + 15)  # nearby events are easier to actually attend
    diff = difficulty_score(blob, kind)
    deadline, _ = find_deadline(blob)
    w, wl = worth(fit, diff)
    return {
        "worth": w, "worth_label": wl,
        "fit": fit, "difficulty": diff, "difficulty_label": difficulty_label(diff),
        "verdict": verdict(fit, diff, kind), "where": place,
        "deadline": deadline.isoformat() if deadline else None,
        "priority": priority(fit, diff, deadline),
    }
