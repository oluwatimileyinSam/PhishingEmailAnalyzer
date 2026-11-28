#!/usr/bin/env python3
"""Opportunity Watcher

Watches official pages for cybersecurity master's opportunities in Europe and the
UK: September 2027 intakes, applications opening, deadlines, fees and
scholarships. Sends one organised report (country, then university, then
programme) to Telegram and email.

It flags that something changed. You still read the official page before acting.
"""
import argparse
import hashlib
import json
import os
import re
import smtplib
import sys
import time
from datetime import date, datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
SOURCES_FILE = ROOT / "sources.json"
DEADLINES_FILE = ROOT / "deadlines.json"
SETTINGS_FILE = ROOT / "settings.json"
STATE_FILE = ROOT / "state" / "state.json"
DIGEST_FILE = ROOT / "state" / "digest.md"

UA = "OpportunityWatcher/1.0 (personal study research)"
TIMEOUT = 25
DELAY_SECONDS = 2.0
REMINDER_DAYS = (30, 14, 7, 1, 0)
MAX_LINE_LEN = 400
FACT_LEN = 170
THIN_PAGE_CHARS = 300
EXCLUDE_UK = False  # set from settings.json
ON_CAMPUS_ONLY = True  # set from settings.json

COUNTRY_ORDER = [
    "Ireland", "Hungary", "Erasmus Mundus (multi-country)", "Estonia", "Latvia",
    "Lithuania", "Finland", "Czech Republic", "UK",
]

CYBER_RE = re.compile(
    r"cyber|information security|infosec|digital forensics|security and forensics|"
    r"network security|it security|security engineering",
    re.I,
)
UK_RE = re.compile(
    r"united kingdom|\bUK\b|scotland|england|wales|northern ireland|great britain|\.ac\.uk|/uk/",
    re.I,
)
VOLATILE_RE = re.compile(r"cookie|privacy policy|copyright|\u00a9|last updated|javascript|skip to", re.I)
BOILER_RE = re.compile(
    r"certain steps in the application process|we tried to guess your citizenship|"
    r"subscribe|newsletter|all rights reserved|click here|sign up|log in|world university rankings",
    re.I,
)
LABEL_RE = re.compile(
    r"^(?:application deadline|deadline|studies commence|start date|tuition fee|application fee|"
    r"duration|intake|application period|applications? open|applications? close)\s*:?$",
    re.I,
)

MONTHS = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
          r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
DATE_RE = re.compile(
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTHS}\b\.?(?:,?\s*\d{{4}})?"
    rf"|\b{MONTHS}\b\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:\.?,?\s*\d{{4}})?"
    rf"|\b\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}\b"
    rf"|\b20\d{{2}}\s*[/-]\s*(?:20)?\d{{2}}\b",
    re.I,
)
YEAR_RE = re.compile(r"\b202[6-9]\b")
MONEY_RE = re.compile(
    r"(?:\u20ac|\u00a3|EUR\s?|GBP\s?|USD\s?|CZK\s?|\$)\s?\d[\d,\.]*|\d[\d,\.]*\s?(?:\u20ac|\u00a3|EUR|GBP|CZK|euros?)",
    re.I,
)
WINDOW_RE = re.compile(
    r"\b(?:open|opens|opened|opening|closed|closes|closing|deadline|deadlines|apply (?:by|before|until)|"
    r"submission|accepting|applications? (?:start|end))\b", re.I)
INTAKE_RE = re.compile(
    r"\b(?:intake|september|january|february|spring|autumn|fall|commence|start date|"
    r"start(?:s|ing)? (?:in|on)|start of (?:study|studies))\b", re.I)
FEE_RE = re.compile(r"\b(?:fee|fees|tuition|cost|per (?:one |an? )?(?:academic )?(?:year|annum|semester))\b", re.I)
FUND_RE = re.compile(r"\b(?:scholarship|scholarships|waiver|discount|stipend|funded|grant|bursary|financial support)\b", re.I)
FUND_DETAIL_RE = re.compile(r"%|\bfull\b|\bfree\b|\bcovers?\b|\b100\b", re.I)

SIGNALS = {
    "2027": re.compile(r"2027"),
    "open": re.compile(
        r"now open|applications? (?:are |is )?(?:now )?open|opens? (?:on|in)|"
        r"call for applications|apply now|admissions? (?:are |is )?open|now accepting|"
        r"applications? (?:are )?being accepted",
        re.I,
    ),
    "deadline": re.compile(r"deadline|closing date|apply (?:by|before)|closes? (?:on|in)", re.I),
    "scholarship": re.compile(
        r"scholarship|tuition waiver|fully funded|stipend|bursary|fee waiver|discount|grant", re.I),
    "closed": re.compile(r"\bclosed\b|not (?:currently )?accepting|no open application", re.I),
}


OPEN_NOW_RE = re.compile(
    r"now open|applications? (?:are |is )?(?:now )?open(?! (?:on|in|from)\b)|admissions? (?:are |is )?open(?! (?:on|in|from)\b)|"
    r"now accepting|applications? (?:are )?being accepted",
    re.I,
)
NOT_YET_RE = re.compile(
    r"not yet (?:been )?(?:published|open|available)|no open application|not open yet|will open|"
    r"expected to open|opens? (?:on|in|from)\b|applications? (?:will )?(?:start|begin)",
    re.I,
)
DEADLINE_LINE_RE = re.compile(r"deadlines?|closes?\b|closed by|apply by|apply before|until|submission", re.I)
MONTH_NUM = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
ONLINE_RE = re.compile(
    r"\b(?:100% online|fully online|online[- ]only|distance learning|delivered online|online delivery|"
    r"online (?:programme|course|learning|study|masters?)|part[- ]time online|blended|hybrid|livestream)\b", re.I)
CAMPUS_RE = re.compile(
    r"\b(?:on[- ]campus|in[- ]person|face[- ]to[- ]face|campus[- ]based|physical presence|"
    r"full[- ]time attendance|attend (?:on[- ]campus )?lectures)\b", re.I)
MODE_LABEL = {"on-campus": "ON CAMPUS", "online": "ONLINE", "hybrid": "BLENDED", "unknown": "MODE NOT VERIFIED"}
STATUS_RANK = {"OPEN": 0, "NOT OPEN YET": 1, "UNKNOWN": 2, "CLOSED": 3, "COULD NOT CHECK": 4}


# ---------------------------------------------------------------- helpers
def load_env():
    """Read a local .env file if present (GitHub Actions writes one from a secret)."""
    p = ROOT / ".env"
    if not p.exists():
        return
    for raw in p.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        k, v = raw.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_json(path, default):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)


def apply_settings():
    global EXCLUDE_UK, ON_CAMPUS_ONLY
    cfg = load_json(SETTINGS_FILE, {})
    EXCLUDE_UK = bool(cfg.get("exclude_uk", False))
    ON_CAMPUS_ONLY = bool(cfg.get("on_campus_only", True))


def excluded(text):
    """True when the UK filter is on and the text mentions the UK."""
    return EXCLUDE_UK and bool(UK_RE.search(text))


def today_local():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Lagos")).date()
    except Exception:
        return datetime.now(timezone.utc).date()


def line_id(line):
    return hashlib.sha1(line.lower().encode("utf-8")).hexdigest()[:12]


def clean_lines(html):
    """Return de-duplicated visible text lines from an HTML page.

    A label line such as "Application deadline" is joined with the value on the
    next line, so the report shows the actual date.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()
    seen, raw_lines = set(), []
    for raw in soup.get_text("\n").splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        has_value = bool(DATE_RE.search(line) or MONEY_RE.search(line))
        if len(line) < 12 and not has_value:
            continue
        if len(line) > MAX_LINE_LEN * 2 or VOLATILE_RE.search(line):
            continue
        if re.search(r"\d{1,2}:\d{2}:\d{2}", line) and not DATE_RE.search(line):
            continue  # live clocks
        raw_lines.append(line)
    out, i = [], 0
    while i < len(raw_lines):
        line = raw_lines[i]
        if LABEL_RE.match(line) and i + 1 < len(raw_lines) and not LABEL_RE.match(raw_lines[i + 1]):
            line = f"{line.rstrip(':')}: {raw_lines[i + 1]}"
            i += 1
        i += 1
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(line[:MAX_LINE_LEN])
    return out


def signal_hits(line):
    return {name for name, rx in SIGNALS.items() if rx.search(line)}


def score_hits(hits):
    s = 0
    s += 2 if "2027" in hits else 0
    s += 2 if "open" in hits else 0
    s += 1 if "deadline" in hits else 0
    s += 1 if "scholarship" in hits else 0
    return s


def is_high(hits):
    return score_hits(hits) >= 3 and "closed" not in hits


def is_specific(line):
    """A useful line has a real fact in it, not just a menu heading or boilerplate."""
    if BOILER_RE.search(line) or len(line.split()) < 4:
        return False
    return bool(DATE_RE.search(line) or YEAR_RE.search(line) or MONEY_RE.search(line)
                or SIGNALS["open"].search(line) or SIGNALS["closed"].search(line)
                or (FUND_RE.search(line) and FUND_DETAIL_RE.search(line)))


def analyse_page(prev_ids, lines):
    """Compare current lines with the previous snapshot.

    Returns (alerts, changed_count). Each alert is (line, hits, is_high).
    """
    prev = set(prev_ids)
    new_lines = [l for l in lines if line_id(l) not in prev]
    alerts = []
    for l in new_lines:
        if excluded(l) or not is_specific(l):
            continue
        hits = signal_hits(l)
        if hits & {"2027", "open", "deadline", "scholarship"}:
            alerts.append((l, hits, is_high(hits)))
    return alerts, len(new_lines)


def page_says_open(lines):
    """True if some line says applications are open (and not closed)."""
    for l in lines:
        if excluded(l):
            continue
        h = signal_hits(l)
        if "open" in h and "closed" not in h and (YEAR_RE.search(l) or DATE_RE.search(l) or "now" in l.lower()):
            return True
    return False


def _pick(cands, n=2):
    """Best n candidates: ones with a date or amount first, shorter first, keep page order."""
    ranked = sorted(range(len(cands)),
                    key=lambda i: (-(bool(DATE_RE.search(cands[i])) + bool(MONEY_RE.search(cands[i]))),
                                   len(cands[i]), i))
    keep = sorted(ranked[:n])
    return [cands[i] for i in keep]


def _short(line):
    line = line.strip()
    return line if len(line) <= FACT_LEN else line[:FACT_LEN - 3].rstrip() + "..."


def extract_facts(lines, per_category=2):
    """Pull specific facts from a page: Status, Intake, Fees, Funding."""
    buckets = {"Status": [], "Intake": [], "Fees": [], "Funding": []}
    used = set()
    for l in lines:
        if excluded(l) or not is_specific(l) or len(l) > 360:
            continue
        key = l.lower()
        if key in used:
            continue
        has_when = bool(DATE_RE.search(l) or YEAR_RE.search(l))
        if WINDOW_RE.search(l) and (has_when or "now" in key):
            buckets["Status"].append(l)
        elif INTAKE_RE.search(l) and has_when:
            buckets["Intake"].append(l)
        elif MONEY_RE.search(l) and FEE_RE.search(l):
            buckets["Fees"].append(l)
        elif FUND_RE.search(l) and (MONEY_RE.search(l) or FUND_DETAIL_RE.search(l)):
            buckets["Funding"].append(l)
        else:
            continue
        used.add(key)
    return {k: [_short(x) for x in _pick(v, per_category)] for k, v in buckets.items() if v}


def first_date(text, anchored=False):
    """First 'D Month YYYY' or 'Month D, YYYY' date in a line, or None.

    With anchored=True the date must come right at the start of the text.
    """
    find = re.match if anchored else re.search
    text = text.lstrip() if anchored else text
    m = find(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})\b\.?,?\s*(\d{{4}})", text, re.I)
    if m:
        day, mon, year = m.group(1), m.group(2), m.group(3)
    else:
        m = find(rf"\b({MONTHS})\b\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b\.?,?\s*(\d{{4}})", text, re.I)
        if not m:
            return None
        mon, day, year = m.group(1), m.group(2), m.group(3)
    try:
        return date(int(year), MONTH_NUM[mon[:3].lower()], int(day))
    except (ValueError, KeyError):
        return None


def _stale(line, today):
    """True when every year in the line is before this year (an old announcement)."""
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", line)]
    return bool(years) and max(years) < today.year


def application_status(lines, today):
    """OPEN, NOT OPEN YET, CLOSED or UNKNOWN, read from the wording on the page."""
    open_hit = future_hit = closed_hit = False
    for l in lines:
        if excluded(l) or _stale(l, today):
            continue
        m = OPEN_NOW_RE.search(l)
        if m:
            d = first_date(l[m.end():], anchored=True)  # only a date right after the phrase is an opening date
            if d and d > today:
                future_hit = True
            else:
                open_hit = True
        elif NOT_YET_RE.search(l):
            future_hit = True
        elif SIGNALS["closed"].search(l):
            closed_hit = True
    if open_hit:
        return "OPEN"
    if future_hit:
        return "NOT OPEN YET"
    if closed_hit:
        return "CLOSED"
    return "UNKNOWN"


def deadline_text(lines, today):
    """The next upcoming deadline on the page, trimmed to the date, or None.

    Deadlines that are already in the past (last cycle's dates) are ignored.
    """
    best = None
    for l in lines:
        if excluded(l) or _stale(l, today):
            continue
        m = DEADLINE_LINE_RE.search(l)
        if not m or not DATE_RE.search(l[m.end():]):
            continue
        tail = re.sub(r"^[\s:,\-]*(?:(?:on|by|is|was|until)\b\s*)?", "", l[m.end():])
        d = first_date(tail)
        if d is not None and d < today:
            continue  # an old deadline
        if d is None and "2027" not in tail:
            continue
        text = _short(tail.strip(" .;"))
        if "2027" in tail:
            return text
        best = best or text
    return best


def page_says_open(lines, today=None):
    """True if the page wording says applications are open now."""
    return application_status(lines, today or today_local()) == "OPEN"


def detect_delivery(lines):
    """What the page wording says about how it is taught: on-campus, online, mixed or None."""
    online = any(ONLINE_RE.search(l) for l in lines if not excluded(l))
    campus = any(CAMPUS_RE.search(l) for l in lines if not excluded(l))
    if online and campus:
        return "mixed"
    if online:
        return "online"
    if campus:
        return "on-campus"
    return None


def source_allowed(src):
    """Sources that are paused, or not taught on campus (when on_campus_only is on), are skipped."""
    if src.get("enabled", True) is False:
        return False
    return not (ON_CAMPUS_ONLY and src.get("mode") in ("online", "hybrid"))


def study_line(src):
    """One line with the study mode, place and length, so you can see it is a physical programme."""
    mode = src.get("mode")
    if not mode or mode == "n/a":
        return None
    label = MODE_LABEL.get(mode, "MODE NOT VERIFIED")
    if mode == "on-campus" and not src.get("mode_verified", False):
        label += " (expected, confirm)"
    parts = [label]
    if src.get("location"):
        parts.append(src["location"])
    if src.get("duration"):
        parts.append(src["duration"])
    return " | ".join(parts)


def expected_dates(src, deadlines):
    """deadlines.json entries that belong to this source (same url or same university)."""
    uni = src.get("university", "").lower()
    out = []
    for d in deadlines:
        if d.get("url") == src.get("url") or (d.get("university") and d["university"].lower() in uni):
            out.append(d)
    return out


def build_application_entry(src, status, dl_text, deadlines, today, delivery=None):
    """One row of the applications dashboard."""
    mine = expected_dates(src, deadlines)
    days_left, exp_deadline, exp_opens = None, None, None
    for d in mine:
        try:
            when = datetime.strptime(d["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        left = (when - today).days
        if d.get("kind") == "deadline" and left >= 0 and (days_left is None or left < days_left):
            days_left, exp_deadline = left, d
        if d.get("kind") == "opens" and left >= 0 and exp_opens is None:
            exp_opens = d
    page_date = first_date(dl_text, anchored=True) if dl_text else None
    if page_date and page_date >= today:
        days_left = (page_date - today).days  # the page's own date is more reliable than my list
    return {"src": src, "status": status, "deadline": dl_text, "days_left": days_left,
            "exp_deadline": exp_deadline, "exp_opens": exp_opens, "delivery": delivery}


def sort_applications(apps):
    return sorted(apps, key=lambda a: (STATUS_RANK.get(a["status"], 9),
                                      a["days_left"] if a["days_left"] is not None else 10 ** 6,
                                      country_rank(a["src"].get("country", ""))))


def render_applications(apps):
    out = []
    for n, a in enumerate(sort_applications(apps), 1):
        s = a["src"]
        who = s.get("university") or s.get("name", "")
        out.append(f"{n}. [{a['status']}] {who} | {source_label(s)} ({s.get('country', '')})")
        study = study_line(s)
        if study:
            out.append(f"   Study: {study}")
        if s.get("fee"):
            out.append(f"   Fee: {s['fee']}")
        if a.get("delivery") == "online" and s.get("mode") != "online":
            out.append("   WARNING: this page's wording suggests ONLINE study. Do not apply until you confirm it is on campus.")
        elif a.get("delivery") == "mixed" and s.get("mode") in ("on-campus", "unknown", None):
            out.append("   Check: the page also mentions online or blended study. Apply to the full-time on-campus option only.")
        if s.get("mode_note"):
            out.append(f"   Note: {s['mode_note']}")
        if a["deadline"]:
            tail = f" ({a['days_left']} days left)" if a["days_left"] is not None else ""
            out.append(f"   Deadline: {a['deadline']}{tail}")
        elif a["exp_deadline"]:
            out.append(f"   Deadline (approximate, confirm): {a['exp_deadline']['date']} "
                       f"({a['days_left']} days left)")
        if a["status"] in ("NOT OPEN YET", "UNKNOWN", "CLOSED") and a["exp_opens"]:
            out.append(f"   Expected to open about: {a['exp_opens']['date']} (approximate, confirm)")
        out.append(f"   Apply: {s.get('apply_url') or s['url']}")
    return out


def extract_listing(html, base_url, link_contains=("/studies/",)):
    """Find cybersecurity programme links on a search listing page."""
    soup = BeautifulSoup(html, "html.parser")
    found = {}
    for a in soup.find_all("a", href=True):
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        href = urljoin(base_url, a["href"]).split("#")[0]
        if len(text) < 6:
            continue
        if link_contains and not any(p in href for p in link_contains):
            continue
        blob = f"{text} {href}"
        if not CYBER_RE.search(blob) or excluded(blob):
            continue
        found[href] = text[:160]
    return found


def due_reminders(deadlines, today, sent, open_urls=None):
    """Return (reminders, open_notices, upcoming). Reminder items are (key, text, url, entry)."""
    open_urls = open_urls or set()
    reminders, open_notices, upcoming = [], [], []
    for d in deadlines:
        try:
            when = datetime.strptime(d["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        left = (when - today).days
        tag = " (approximate, confirm)" if d.get("approx") else ""
        url = d.get("url", "")
        if 0 <= left <= 60:
            upcoming.append((left, d, f"{d['name']}: {d['date']}{tag}"))
        if left in REMINDER_DAYS:
            key = f"{d['name']}|{left}"
            if key not in sent:
                when_txt = "today" if left == 0 else f"in {left} day{'s' if left != 1 else ''}"
                reminders.append((key, f"{d['name']} is {when_txt} ({d['date']}){tag}", url, d))
        if d.get("kind") == "opens" and -30 <= left < 0:
            key = f"{d['name']}|opened"
            if key not in sent:
                if url in open_urls:
                    text = f"{d['name']}: the official page says applications are OPEN now. Apply or check the details."
                else:
                    text = (f"{d['name']} was expected {abs(left)} days ago{tag}. "
                            "The page does not say it is open yet. Check the page.")
                open_notices.append((key, text, url, d))
    upcoming.sort(key=lambda x: x[0])
    return reminders, open_notices, upcoming


# ---------------------------------------------------------------- report layout
def country_rank(c):
    return COUNTRY_ORDER.index(c) if c in COUNTRY_ORDER else len(COUNTRY_ORDER)


def source_label(s):
    return s.get("label") or s.get("name") or s.get("url", "")


def group_by_country_uni(items):
    """items: list of (src_dict, payload). Returns {country: {university: [(src, payload)]}}.

    Countries follow COUNTRY_ORDER. Universities and pages keep the order in sources.json.
    """
    out = {}
    for src, payload in sorted(items, key=lambda x: country_rank(x[0].get("country", ""))):
        country = src.get("country", "Other")
        uni = src.get("university") or src.get("name", "Other")
        out.setdefault(country, {}).setdefault(uni, []).append((src, payload))
    return out


def render_grouped(items, render_entry):
    lines = []
    for country, unis in group_by_country_uni(items).items():
        lines.append(f"== {country.upper()} ==")
        for uni, entries in unis.items():
            lines.append(uni)
            for src, payload in entries:
                lines.extend(render_entry(src, payload))
        lines.append("")
    return lines


def render_change_entry(src, payload):
    out = [f"  {source_label(src)}"]
    for text, high in payload:
        out.append(f"    - {'[HIGH] ' if high else ''}{text}")
    out.append(f"    {src['url']}")
    return out


LABEL_PREFIX_RE = re.compile(
    r"^(?:application deadline|deadline|studies commence|start date|tuition fee|application fee|"
    r"duration|intake|application period|applications? (?:open|close))\s*:", re.I)


def fact_line(category, value):
    """Avoid doubled labels such as 'Status: Application deadline: ...'."""
    return value if LABEL_PREFIX_RE.match(value) else f"{category}: {value}"


def render_board_entry(src, facts):
    out = [f"  {source_label(src)}"]
    if facts:
        for k, vals in facts.items():
            for v in vals:
                out.append(f"    {fact_line(k, v)}")
    else:
        out.append("    (no dates or amounts found on this page yet)")
    out.append(f"    {src['url']}")
    return out


def build_digest(today, checked, total, act, changes, new_programmes, upcoming,
                 board, board_due, problems, not_monitored, apps=None, apps_due=False):
    scope = "Europe, UK excluded" if EXCLUDE_UK else "Europe and UK"
    out = [f"OPPORTUNITY WATCHER, {today.strftime('%a %d %b %Y')}",
           f"Cybersecurity master's, {scope}. Checked {checked} of {total} pages.", ""]
    if act:
        out.append("ACT NOW")
        for country, uni, text, url in act:
            out.append(f"- {country} | {uni}: {text}")
            if url:
                out.append(f"  {url}")
        out.append("")
    if apps and apps_due:
        out.append("APPLICATIONS (September 2027 intake), open first, then most urgent")
        out.append("")
        out += render_applications(apps)
        out.append("")
    if changes:
        out.append("WHAT CHANGED")
        out.append("")
        out += render_grouped([(c["src"], c["items"]) for c in changes.values()], render_change_entry)
    if new_programmes:
        out.append("NEW CYBERSECURITY PROGRAMMES")
        for src, text, href in new_programmes[:15]:
            out.append(f"- {src.get('country', '')}: {text}\n  {href}")
        out.append("")
    if upcoming:
        out.append("COMING UP (next 60 days)")
        for left, d, text in upcoming:
            who = f"{d.get('country', '')} | {d.get('university', '')}: " if d.get("country") else ""
            out.append(f"- In {left} days: {who}{text}")
        out.append("")
    if board_due:
        out.append("DETAILS BY COUNTRY (sent on the first run and every Monday. If it stops, the bot has stopped.)")
        out.append("")
        out += render_grouped(board, render_board_entry)
    if problems:
        out.append("COULD NOT CHECK")
        for src, text in problems:
            out.append(f"- {src.get('country', '')} | {src.get('university', '')} | {source_label(src)}: {text}")
            out.append(f"  {src['url']}")
        out.append("")
    if board_due and not_monitored:
        out.append("NOT MONITORED YET")
        out += [f"- {x}" for x in not_monitored]
        out.append("")
    out.append("Always confirm on the official page before you act.")
    return "\n".join(out)


# ---------------------------------------------------------------- network
_robots_cache = {}


def allowed_by_robots(url):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    rp = _robots_cache.get(base)
    if rp is None:
        rp = robotparser.RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=10)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        _robots_cache[base] = rp
    try:
        return rp.can_fetch(UA, url)
    except Exception:
        return True


def fetch(url):
    """Return (ok, html_bytes_or_error)."""
    if not allowed_by_robots(url):
        return False, "robots.txt does not allow this page"
    last = "unknown error"
    for attempt in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en"}, timeout=TIMEOUT)
            if r.status_code == 200:
                return True, r.content  # raw bytes: BeautifulSoup detects the encoding itself
            last = f"HTTP {r.status_code}"
            if r.status_code < 500:
                break
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(3 * (attempt + 1))
    return False, last


# ---------------------------------------------------------------- notifications
def telegram_settings():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return (token, chat) if token and chat else None


def email_settings():
    to = os.getenv("EMAIL_TO", "").strip()
    user = os.getenv("SMTP_USER", "").strip()
    pw = os.getenv("SMTP_PASSWORD", "").replace(" ", "").strip()  # Gmail shows app passwords with spaces
    if not (to and user and pw):
        return None
    return {
        "to": to,
        "user": user,
        "password": pw,
        "from": os.getenv("EMAIL_FROM", "").strip() or user,
        "host": os.getenv("SMTP_HOST", "").strip() or "smtp.gmail.com",
        "port": int(os.getenv("SMTP_PORT", "").strip() or 465),
    }


def channels_configured():
    out = []
    if telegram_settings():
        out.append("telegram")
    if email_settings():
        out.append("email")
    return out


def split_message(text, limit=3800):
    """Split on country and blank-line boundaries first, then on lines."""
    chunks, cur = [], ""
    for line in text.splitlines(keepends=True):
        starts_block = (line.startswith("== ") or line.startswith("DETAILS BY COUNTRY") or line.startswith("WHAT CHANGED")
                        or line.startswith("APPLICATIONS"))
        if cur and (len(cur) + len(line) > limit or (starts_block and len(cur) > limit * 0.6)):
            chunks.append(cur)
            cur = ""
        cur += line
    if cur:
        chunks.append(cur)
    return chunks


def send_telegram(text):
    """True if sent, False if failed, None if not configured."""
    cfg = telegram_settings()
    if not cfg:
        return None
    token, chat = cfg
    ok = True
    for c in split_message(text):
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                data={"chat_id": chat, "text": c, "disable_web_page_preview": "true"},
                timeout=20,
            )
            ok = ok and r.status_code == 200
        except requests.RequestException:
            ok = False
    return ok


def build_email(cfg, subject, body):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["from"]
    msg["To"] = cfg["to"]
    msg.set_content(body)
    return msg


def send_email(subject, body):
    """True if sent, False if failed, None if not configured."""
    cfg = email_settings()
    if not cfg:
        return None
    msg = build_email(cfg, subject, body)
    try:
        if cfg["port"] == 465:
            with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=30) as s:
                s.login(cfg["user"], cfg["password"])
                s.send_message(msg)
        else:
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=30) as s:
                s.starttls()
                s.login(cfg["user"], cfg["password"])
                s.send_message(msg)
        return True
    except Exception as e:
        print(f"Email failed: {type(e).__name__}")
        return False


def notify(subject, body):
    """Send to every configured channel. Returns {channel: True/False/None}."""
    results = {"telegram": send_telegram(body), "email": send_email(subject, body)}
    if all(v is None for v in results.values()):
        print("No notification channel configured. Printing the message instead.\n")
        print(body)
    for name, v in results.items():
        if v is not None:
            print(f"{name}: {'sent' if v else 'FAILED'}")
    return results


def build_subject(act_count, new_count, change_count, board=False):
    if act_count:
        return f"Opportunity Watcher: {act_count} to act on"
    if new_count:
        return f"Opportunity Watcher: {new_count} new programme{'s' if new_count != 1 else ''}"
    if change_count:
        return "Opportunity Watcher: page changes to check"
    if board:
        return "Opportunity Watcher: weekly applications update"
    return "Opportunity Watcher: update"


# ---------------------------------------------------------------- main run
def run(args):
    apply_settings()
    today = today_local()
    cfg = load_json(SOURCES_FILE, {"sources": []})
    dl = load_json(DEADLINES_FILE, {"deadlines": []})
    state = load_json(STATE_FILE, {})
    for k in ("pages", "listings", "failures", "reminders", "problem_seen", "status"):
        state.setdefault(k, {})

    skipped_online = [s for s in cfg["sources"] if s.get("enabled", True) and not source_allowed(s)]
    sources = [s for s in cfg["sources"] if source_allowed(s)]
    if args.only:
        sources = [s for s in sources if args.only.lower() in (s.get("name", "") + source_label(s)
                                                              + s.get("university", "")).lower()]

    changes, new_programmes, board, problems = {}, [], [], []
    apps, status_changed = [], False
    open_urls, first_run, checked = set(), False, 0

    def add_problem(src, text):
        """Report a problem at most once a week per source, so a broken page does not spam you."""
        seen = state["problem_seen"].get(src["url"])
        if seen and (today - date.fromisoformat(seen)).days < 7:
            return
        state["problem_seen"][src["url"]] = today.isoformat()
        problems.append((src, text))

    for i, s in enumerate(sources):
        if i:
            time.sleep(DELAY_SECONDS)
        url = s["url"]
        ok, body = fetch(url)
        if not ok:
            n = state["failures"].get(url, 0) + 1
            state["failures"][url] = n
            extra = f", failing for {n} runs" if n >= 3 else ""
            flag = "" if s.get("verified", True) else " [URL not verified]"
            add_problem(s, f"{body}{extra}{flag}")
            if s.get("apply"):
                apps.append(build_application_entry(s, "COULD NOT CHECK", None, dl["deadlines"], today))
            continue
        state["failures"][url] = 0
        checked += 1

        if s.get("type") == "listing":
            found = extract_listing(body, url, tuple(s.get("link_contains", ["/studies/"])))
            prev = state["listings"].get(url)
            if not found:
                add_problem(s, "no cybersecurity links found (page may need a browser)")
                continue
            if prev is None:
                first_run = True
                board.append((s, {"Tracked": [f"{len(found)} cybersecurity programmes"]}))
            else:
                new_programmes += [(s, t, h) for h, t in found.items() if h not in prev["links"]]
            state["listings"][url] = {"links": found}
            continue

        lines = clean_lines(body)
        if sum(len(l) for l in lines) < THIN_PAGE_CHARS:
            add_problem(s, "very little text found (page may load with JavaScript)")
        board.append((s, extract_facts(lines)))
        status = application_status(lines, today)
        if status == "OPEN":
            open_urls.add(url)
        if s.get("apply"):
            apps.append(build_application_entry(s, status, deadline_text(lines, today), dl["deadlines"], today,
                                                detect_delivery(lines)))
            old_status = state["status"].get(url)
            if old_status and old_status != status:
                status_changed = True
                entry = changes.setdefault(url, {"src": s, "items": []})
                entry["items"].append((f"APPLICATION STATUS CHANGED: {old_status} -> {status}", status == "OPEN"))
            state["status"][url] = status
        prev = state["pages"].get(url)
        if prev is None:
            first_run = True
        else:
            alerts, changed = analyse_page(prev["ids"], lines)
            entry = changes.setdefault(url, {"src": s, "items": []})
            for line, hits, is_h in alerts:
                entry["items"].append((line, is_h))
            if changed >= 10 and not alerts:
                entry["items"].append((f"Page changed ({changed} lines) but no dates or amounts found. Worth a quick look.", False))
            if not entry["items"]:
                del changes[url]
        state["pages"][url] = {"ids": [line_id(l) for l in lines]}

    reminders, open_notices, upcoming = due_reminders(dl["deadlines"], today, state["reminders"], open_urls)

    act = [(d.get("country", ""), d.get("university", ""), text, url) for _, text, url, d in open_notices + reminders]
    for c in changes.values():
        for text, high in c["items"]:
            if high:
                act.append((c["src"].get("country", ""), c["src"].get("university", ""), text, c["src"]["url"]))

    board_due = first_run or (today.weekday() == 0 and state.get("board_date") != today.isoformat())
    apps_due = board_due or status_changed
    not_monitored = list(cfg.get("not_monitored", []))
    if skipped_online:
        names = ", ".join(f"{x.get('university', '')} ({source_label(x)})" for x in skipped_online)
        not_monitored.append(f"Skipped because they are not taught on campus: {names}")
    digest = build_digest(today, checked, len(sources), act, changes, new_programmes, upcoming,
                          board, board_due, problems, not_monitored, apps, apps_due)
    n_changes = sum(len(c["items"]) for c in changes.values())
    subject = build_subject(len(act), len(new_programmes), n_changes, board_due)

    if args.dry_run:
        print(digest)
        print("\n[dry run: nothing saved or sent]")
        return 0

    has_news = bool(act or new_programmes or changes or board_due or problems)
    should_send = has_news or args.always_send
    if should_send:
        results = notify(subject, digest)
        if channels_configured() and not any(v for v in results.values() if v is not None):
            print("Could not deliver on any channel. State not saved, so this will be retried on the next run.")
            return 1
        if board_due:
            state["board_date"] = today.isoformat()
        DIGEST_FILE.parent.mkdir(parents=True, exist_ok=True)
        DIGEST_FILE.write_text(digest + "\n", encoding="utf-8")
    else:
        print("Nothing new. No message sent.")

    for key, _, _, _ in open_notices + reminders:
        state["reminders"][key] = today.isoformat()
    state["last_run"] = today.isoformat()
    save_json(STATE_FILE, state)
    return 0


def loop(args, hours, max_runs=None):
    """Always-on mode for a server or a spare computer."""
    n = 0
    while True:
        try:
            run(args)
        except Exception as e:  # never let the loop die
            print(f"Run failed: {type(e).__name__}: {e}")
        n += 1
        if max_runs and n >= max_runs:
            return 0
        time.sleep(hours * 3600)


def main():
    ap = argparse.ArgumentParser(description="Cybersecurity master's opportunity watcher (Europe and UK)")
    ap.add_argument("--dry-run", action="store_true", help="print the report, save and send nothing")
    ap.add_argument("--always-send", action="store_true", help="send a report even when nothing is new")
    ap.add_argument("--only", help="check only sources whose name, label or university contains this text")
    ap.add_argument("--test-notify", "--test-telegram", dest="test_notify", action="store_true",
                    help="send a test message to every configured channel and exit")
    ap.add_argument("--loop", type=float, metavar="HOURS", help="keep running, checking every HOURS hours")
    args = ap.parse_args()
    load_env()
    if args.test_notify:
        if not channels_configured():
            print("Nothing is configured yet. Run: python setup_wizard.py")
            return 1
        res = notify("Opportunity Watcher test", "Opportunity Watcher test message. This channel is working.")
        return 0 if any(v for v in res.values() if v is not None) else 1
    if args.loop:
        return loop(args, args.loop)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
