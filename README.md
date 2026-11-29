# Opportunity radar

Every morning (08:00 India time) a free GitHub Action collects semiconductor-device internships and conferences,
scores them (fit to your profile + difficulty), updates a website, and sends you new matches by email and Discord DM.

## Set up (about 20 minutes, no cost)

1. **Create a GitHub repo** and upload everything in this folder.
2. **Turn on the website**: repo Settings > Pages > Deploy from branch > `main`, folder `/docs`. Your dashboard is at `https://<you>.github.io/<repo>/`.
3. **Add sources**: make 3-4 Google Alerts (google.com/alerts) such as `semiconductor internship India`, `VLSI TCAD internship`, `semiconductor conference India 2027`, `Ga2O3 workshop`. Set "Deliver to" = RSS feed, copy each feed link into `sources.yaml` where it says `PASTE_ALERT_RSS_URL_n`.
4. **Add secrets** (repo Settings > Secrets and variables > Actions). All are optional; use the channels you want:
   - Email (Gmail): `EMAIL_USER` (your Gmail), `EMAIL_APP_PASSWORD` ([create an app password](https://myaccount.google.com/apppasswords), needs 2-step verification), `EMAIL_TO` (where to send).
   - Discord DM: `DISCORD_BOT_TOKEN` (your existing study bot's token works), `DISCORD_USER_ID` (Discord > Settings > Advanced > Developer Mode, then right-click yourself > Copy User ID). The bot must share a server with you, and your DMs must allow server members.
   - Optional variable (Variables tab): `SITE_URL` = your dashboard link, so alerts include it.
5. **Run it once**: repo Actions tab > daily-radar > Run workflow. Open the dashboard afterwards.

## How scores work (rules live in `scoring.py` and `profile.yaml`)

- **Fit (0-100)**: keyword weights from `profile.yaml` (Ga2O3, Schottky, TCAD, power devices, wide bandgap...). Off-profile words (web developer, marketing) lower it. Items mentioning none of the gate keywords are dropped.
- **Difficulty**: starts from a base, then adds for top-tier organisations, M.Tech/PhD or publication requirements, CGPA cutoffs, paid roles, international scope, and conference paper submissions; subtracts for workshops, free events and beginner-friendly wording. Bands: Easy, Medium, Hard, Very hard.
- **Verdict**: Apply now / Attend (high fit, not too hard), Stretch (high fit, hard), Maybe, Low priority. Low priority items are hidden on the site.
- These are estimates from text, not predictions. Check each official page before applying.

## Things to know

- The `links` sources (Internshala, WikiCFP, IEEE EDS) are starter pages I couldn't test from here. If one breaks, the dashboard's "Source health" shows it; fix or replace its URL in `sources.yaml`.
- LinkedIn blocks scraping. Use a Google Alert for it, or add LinkedIn email alerts separately.
- Deadlines are found by pattern matching on the text, so some items will show "No deadline found".
- Try it offline: `python collector.py --demo --out /tmp/demo.json`.
