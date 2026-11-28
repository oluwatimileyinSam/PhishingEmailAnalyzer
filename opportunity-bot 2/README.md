# Opportunity Watcher

Watches official pages for cybersecurity master's opportunities in Europe and the
UK. It looks for September 2027 intakes, applications opening, deadlines, fees and
scholarships. It sends one organised report to your Telegram and your email. It
runs free on GitHub, so your laptop can be off.

It flags that something changed. Always read the official page before you act.

## What the report looks like

Applications come first. For every programme you get three answers: is it open, when
does it close, and where do you apply. Details by country come after.

```
OPPORTUNITY WATCHER, Sun 22 Nov 2026
Cybersecurity master's, Europe and UK. Checked 29 of 30 pages.

ACT NOW
- Hungary | Stipendium Hungaricum: APPLICATION STATUS CHANGED: NOT OPEN YET -> OPEN

APPLICATIONS (September 2027 intake), open first, then most urgent
1. [OPEN] CYBERSURE | Official site (Erasmus Mundus (multi-country))
   Study: ON CAMPUS | Trondheim and Gjovik (Norway), then a partner university | 2 years (120 ECTS)
   Fee: Erasmus Mundus scholarships cover tuition, travel and living costs
   Deadline: January 4th. 2027 23:59 (GMT +1) (43 days left)
   Apply: https://cybersure-master.eu/
2. [NOT OPEN YET] TalTech | Admissions (Estonia)
   Study: ON CAMPUS (expected, confirm) | Tallinn | 2 years
   Expected to open about: 2027-02-01 (approximate, confirm)
   Apply: https://taltech.ee/en/cyber-msc
...
WHAT CHANGED                      (only when a page changed)
COMING UP (next 60 days)
DETAILS BY COUNTRY                (first run and every Monday)
== IRELAND ==
ATU (Atlantic Technological University)
  MSc Computing in Cybersecurity (programme page)
    Studies commence: 12 Jan 2027
    Tuition fee: EUR 11,000 per year
    https://...
```

Only physical, on-campus programmes are watched. Each programme shows how it is
taught, where, for how long and the fee. If a page's wording mentions online or
blended study, the report adds a warning so you do not apply to the wrong version.
"expected, confirm" means I did not see the on-campus wording on that page yet.

Status is one of OPEN, NOT OPEN YET, CLOSED, UNKNOWN or COULD NOT CHECK. It is read
from the wording on the page. Past deadlines from the last cycle are ignored, so
you only see dates that are still ahead. The dashboard appears on the first run,
every Monday, and any day a programme's status changes. The most important alert is
a programme changing to OPEN: it goes straight to ACT NOW.

Country order: Ireland, Hungary, Erasmus Mundus, Estonia, Latvia, Lithuania,
Finland, Czech Republic, UK. The Monday report also means the bot is alive. If a
Monday passes with no report, the bot has stopped.

## How it works

1. **Fetch.** Every 3 hours it downloads each page in `sources.json`.
2. **Clean.** It keeps visible text, joins labels with their values ("Application
   deadline" + "2 Oct 2026"), and drops menus, cookie text and clocks.
3. **Compare.** It compares today's lines with the saved snapshot in `state/`.
   Only NEW lines are looked at.
4. **Score.** A new line is reported only if it holds a real fact: a date, an
   amount, a year, or open/closed wording. 2027 plus "open" is marked HIGH. Lines
   that say "closed" or "no open application" are never HIGH.
5. **Read the status.** For each application page it decides OPEN, NOT OPEN YET,
   CLOSED or UNKNOWN. A date counts as an opening date only if it comes right after
   the word "open", so "now open, deadline 15 January 2027" is correctly OPEN. Old
   announcements and last cycle's dates are ignored. It also pulls Status, Intake,
   Fees and Funding lines for the country details.
6. **Remind.** It reads `deadlines.json` and alerts at 30, 14, 7, 1 and 0 days. If an
   expected opening date has passed, it checks what the page says and tells you
   whether the page says it is open.
7. **Notify.** One report to Telegram and email. If both fail, nothing is saved and
   it retries on the next run, so an alert is never lost.
8. **Stay quiet.** No message when nothing is new.

## Setup

**Step 1. Install.**
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

**Step 2. Run the wizard.** It asks for your details, saves them to `.env`, and sends
a test message to each channel.
```
python setup_wizard.py
```

**Step 3. Put it on GitHub so it runs 24/7.**
1. Create a **private** GitHub repo and push this folder. Include `.github`.
2. Add ONE secret named `ENV_FILE` and paste the whole content of your `.env` file.
   Repo, Settings, Secrets and variables, Actions, New repository secret.
   (The wizard can do this for you if you use the GitHub CLI: `gh auth login`.)
3. Actions tab, Opportunity Watcher, Run workflow. The first run sends the full
   status board. After that it runs by itself every 3 hours.

## Updating an existing repo

```
cd path/to/your/opportunity-bot
unzip -o ~/Downloads/opportunity-bot.zip -d /tmp/ob
cp /tmp/ob/opportunity-bot/{bot.py,sources.json,deadlines.json,test_bot.py,README.md,setup_wizard.py} .
git rm -f --ignore-unmatch state/state.json     # so you get a fresh full status board
git add -A
git commit -m "Update watcher"
git push
```
Then run the workflow once from the Actions tab.

## 24/7: what that really means

- **GitHub Actions (recommended).** Runs in the cloud every 3 hours, all day, every
  day, with your laptop off. An alert arrives within about 3 hours of a page
  changing. Change `cron: "0 */3 * * *"` in `.github/workflows/watch.yml` to run more
  or less often. Hourly would use more than the free monthly minutes on a private repo.
- **Always-on computer.** `python bot.py --loop 3` on a server or Raspberry Pi. A
  laptop that sleeps is not 24/7.
- Scheduled runs can start a few minutes late. This is normal for GitHub.

## Commands

```
python setup_wizard.py            # enter Telegram and email details, test them
python bot.py --test-notify       # send a test to every configured channel
python bot.py --dry-run           # print the report, save and send nothing
python bot.py                     # one real run
python bot.py --always-send       # send a report even if nothing is new
python bot.py --only TalTech      # check only sources matching this text
python bot.py --loop 3            # keep running, every 3 hours
python test_bot.py                # offline tests
```

## Change what it watches

- **Add a university or page:** add an entry to `sources.json` with `country`,
  `university`, `label` and `url`. Add `"apply": true` to the main application page,
  and `"apply_url"` if the link to apply is a different page. The country must be in `COUNTRY_ORDER` in
  `bot.py`, or it is listed last.
- **Pause a page:** set `"enabled": false` on it.
- **Add or fix a deadline:** edit `deadlines.json`. When you confirm a date on the
  official page, set `"approx": false`.
- **UK on or off:** `settings.json`, `"exclude_uk"`.
- **On campus only:** `settings.json`, `"on_campus_only": true`. Programmes marked
  `"mode": "online"` or `"hybrid"` in `sources.json` are skipped. Every application
  page needs `mode`, `location` and `duration`. Add `fee` and `mode_note` if useful.

## Why some sites are not watched

Mastersportal and ScholarshipPortal block automated visits (HTTP 403), so they are
kept in `disabled_sources` only. This means the bot cannot discover brand new
programmes by itself. It watches the official pages of the programmes you already
shortlisted. Germany and the Netherlands are not researched yet.

## Limits

- Pages that build their content with JavaScript may show too little text. The
  report says so.
- Some sites block automated visits. The bot respects robots.txt and waits 2
  seconds between requests.
- It does not log in to any portal and does not apply for you.
- Year-specific URLs (for example Vilnius Tech's 2025/2026 page) may need updating
  each year.

## Troubleshooting

- **No test message:** run `python setup_wizard.py` again. For Gmail use an app
  password, and 2-Step Verification must be on.
- **Green run but no message:** the `ENV_FILE` secret is missing or empty.
- **"could not check" with HTTP 403 or 404:** the page moved or blocks bots. Fix
  the URL in `sources.json` or pause it.
- **Long first report:** that is the status board. After it, only changes are sent.

## Files

- `bot.py` the watcher
- `setup_wizard.py` asks for your details and tests them
- `sources.json` pages to watch, by country and university
- `deadlines.json` dates for reminders
- `settings.json` UK on or off
- `test_bot.py` offline tests
- `state/` snapshots and the latest report (created by the bot)
- `.github/workflows/watch.yml` the 3-hourly schedule
