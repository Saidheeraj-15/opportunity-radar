"""Send new, high-fit items by email and as a Discord DM. Each channel is optional."""
import json, os, smtplib, sys
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path
import requests, yaml

ROOT = Path(__file__).parent
DATA = ROOT / "docs" / "data" / "items.json"
MIN_FIT = yaml.safe_load((ROOT / "profile.yaml").read_text())["alert_min_fit"]
SITE = os.environ.get("SITE_URL", "")


def line(i):
    dl = f" | deadline {i['deadline']}" if i["deadline"] else ""
    where = " · ".join(x for x in (i.get("mode"), i.get("place")) if x) or "location not listed"
    return f"[{i['verdict']}] {i['title']}\n  {where}\n  fit {i['fit']}% | {i['difficulty_label']}{dl}\n  {i['url']}"


def build(items):
    today = date.today()
    new = [i for i in items if not i["notified"] and i.get("show", True) and i["fit"] >= MIN_FIT]
    soon = []
    if today.weekday() == 0:  # Monday digest
        soon = [i for i in items if i.get("show", True) and i["deadline"] and today <= date.fromisoformat(i["deadline"]) <= today + timedelta(days=14)]
    parts = []
    if new: parts.append("NEW\n" + "\n\n".join(line(i) for i in new))
    if soon: parts.append("DEADLINES IN THE NEXT 14 DAYS\n" + "\n\n".join(line(i) for i in soon))
    if parts and SITE: parts.append(f"Dashboard: {SITE}")
    return new, "\n\n".join(parts)


def send_email(body):
    u, p, to = (os.environ.get(k) for k in ("EMAIL_USER", "EMAIL_APP_PASSWORD", "EMAIL_TO"))
    if not (u and p and to): return False
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = "Opportunity radar: new matches", u, to
    m.set_content(body)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(u, p); s.send_message(m)
    return True


def send_discord(body):
    tok, uid = os.environ.get("DISCORD_BOT_TOKEN"), os.environ.get("DISCORD_USER_ID")
    if not (tok and uid): return False
    h = {"Authorization": f"Bot {tok}", "Content-Type": "application/json"}
    ch = requests.post("https://discord.com/api/v10/users/@me/channels", headers=h, json={"recipient_id": uid}, timeout=20)
    ch.raise_for_status()
    cid = ch.json()["id"]
    for k in range(0, len(body), 1900):  # Discord limit is 2000 chars per message
        requests.post(f"https://discord.com/api/v10/channels/{cid}/messages", headers=h,
                      json={"content": body[k:k + 1900]}, timeout=20).raise_for_status()
    return True


def main():
    data = json.loads(DATA.read_text())
    new, body = build(data["items"])
    if not body:
        print("nothing to send"); return
    sent = []
    for name, fn in (("email", send_email), ("discord", send_discord)):
        try:
            if fn(body): sent.append(name)
        except Exception as ex:
            print(f"{name} failed: {ex}", file=sys.stderr)
    print("sent via:", sent or "nothing (no channel configured or all failed)")
    if sent:
        ids = {i["id"] for i in new}
        for i in data["items"]:
            if i["id"] in ids: i["notified"] = True
        DATA.write_text(json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
