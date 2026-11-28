"""Offline tests for the Opportunity Watcher. Run: python test_bot.py"""
import os
import tempfile
from datetime import date
from pathlib import Path
from unittest import mock

import bot
import setup_wizard

PAGE_V1 = """
<html><body>
<nav>Home About Contact us today please</nav>
<p>MSc Cybersecurity is a two year programme taught in English.</p>
<p>Applications for September 2026 are closed.</p>
<script>var x = 'applications open 2027';</script>
</body></html>
"""
PAGE_V2 = PAGE_V1.replace(
    "</body>",
    "<p>Applications for the September 2027 intake are now open. Deadline: 1 April 2027.</p>"
    "<p>Scholarship for the best candidates covers the full tuition fee.</p>"
    "<p>Our partner in the UK offers a September 2027 intake too, applications now open.</p>"
    "<p>Scholarships</p>"
    "</body>",
)

# Real lines taken from the first report
REAL_LINES = [
    "Scholarships",
    "Fees and Grants",
    "Certain steps in the application process, such as applicable deadlines, application form questions or other tasks may depend on the category you choose here.",
    "We tried to guess your citizenship based on your current location. In case we are wrong, please correct it.",
    ") World University Rankings 2027.",
    "Application is open for intake 2027",
    "Applications open November 16th. 2026 from 09:00 AM (GMT +1) and will be closed by January 4th. 2027 23:59 PM (GMT +1).",
    "\u20ac4690 per one academic year (2026-2027)",
    "New opportunities for postgraduate study at UL as Spring 2027 applications open",
    "Fees, Scholarships and Funding",
    "Application deadlines: 15 Dec 2024 - 15 Apr 2025",
]

ENV_KEYS = ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "EMAIL_TO", "SMTP_USER",
            "SMTP_PASSWORD", "EMAIL_FROM", "SMTP_HOST", "SMTP_PORT"]


def clear_env():
    for k in ENV_KEYS:
        os.environ.pop(k, None)


def src(country, uni, label, url="http://x"):
    return {"country": country, "university": uni, "label": label, "url": url}


# ---------------------------------------------------------------- cleaning
def test_clean_lines_ignores_scripts_and_dupes():
    lines = bot.clean_lines(PAGE_V1)
    assert not any("var x" in l for l in lines)
    assert len(lines) == len(set(l.lower() for l in lines))


def test_label_and_value_lines_are_merged():
    html = "<div><p>Application deadline</p><p>2 Oct 2026, 23:59:59</p><p>Studies commence</p><p>12 Jan 2027</p></div>"
    lines = bot.clean_lines(html)
    assert "Application deadline: 2 Oct 2026, 23:59:59" in lines
    assert "Studies commence: 12 Jan 2027" in lines


def test_live_clock_lines_are_dropped():
    assert bot.clean_lines("<p>Server time now 12:03:45 refreshing</p>") == []


def test_euro_sign_survives_when_no_charset_is_declared():
    html_bytes = "<p>Tuition fee: \u20ac11,000 per year for Nigerian applicants</p>".encode("utf-8")
    facts = bot.extract_facts(bot.clean_lines(html_bytes))
    assert any("\u20ac11,000" in v for v in facts["Fees"])


# ---------------------------------------------------------------- facts
def test_headings_and_boilerplate_are_not_facts():
    junk = REAL_LINES[:5] + ["Fees, Scholarships and Funding"]
    assert bot.extract_facts(junk) == {}


def test_real_lines_give_specific_facts():
    facts = bot.extract_facts(REAL_LINES)
    window = " | ".join(facts["Status"])
    assert "November 16th" in window or "Application is open for intake 2027" in window
    assert any("4690" in f for f in facts["Fees"])
    flat = " ".join(sum(facts.values(), []))
    assert "Certain steps" not in flat and "guess your citizenship" not in flat
    # each real page is read on its own
    ul = bot.extract_facts([REAL_LINES[8], REAL_LINES[1]])
    assert any("Spring 2027" in v for v in sum(ul.values(), []))
    muni = bot.extract_facts([REAL_LINES[10]])
    assert any("15 Dec 2024" in v for v in muni["Status"])


def test_facts_are_short():
    long_line = "Applications are open until 1 April 2027 " + "and more detail " * 15
    for vals in bot.extract_facts([long_line]).values():
        assert all(len(v) <= bot.FACT_LEN for v in vals)


def test_page_says_open():
    assert bot.page_says_open(["Application is open for intake 2027"])
    assert not bot.page_says_open(["There is NO OPEN APPLICATION for 2027/2028 right now"])
    assert not bot.page_says_open(["Applications for 2026 are closed"])


# ---------------------------------------------------------------- alerts
def test_uk_is_included_by_default():
    bot.EXCLUDE_UK = False
    v1 = bot.clean_lines(PAGE_V1)
    alerts, _ = bot.analyse_page([bot.line_id(l) for l in v1], bot.clean_lines(PAGE_V2))
    texts = [a[0] for a in alerts]
    assert any("September 2027 intake are now open" in t for t in texts)
    assert any("Scholarship for the best" in t for t in texts)
    assert any("UK" in t for t in texts)
    assert any(a[2] for a in alerts), "2027 plus now open must be HIGH"


def test_menu_headings_never_alert():
    v1 = bot.clean_lines(PAGE_V1)
    alerts, _ = bot.analyse_page([bot.line_id(l) for l in v1], bot.clean_lines(PAGE_V2))
    assert not any(a[0].strip() == "Scholarships" for a in alerts)


def test_uk_can_be_excluded_with_the_setting():
    bot.EXCLUDE_UK = True
    try:
        v1 = bot.clean_lines(PAGE_V1)
        alerts, _ = bot.analyse_page([bot.line_id(l) for l in v1], bot.clean_lines(PAGE_V2))
        assert not any("UK" in a[0] for a in alerts)
    finally:
        bot.EXCLUDE_UK = False


def test_closed_wording_is_not_high():
    assert not bot.is_high(bot.signal_hits("Applications for 2027 are closed. Deadline passed."))
    assert not bot.is_high(bot.signal_hits("There is NO OPEN APPLICATION for 2027."))


def test_no_change_no_alerts():
    v1 = bot.clean_lines(PAGE_V1)
    alerts, changed = bot.analyse_page([bot.line_id(l) for l in v1], v1)
    assert alerts == [] and changed == 0


# ---------------------------------------------------------------- layout
def test_countries_follow_the_priority_order_and_unknown_goes_last():
    items = [
        (src("UK", "RGU", "a"), 1), (src("Narnia", "Lion U", "b"), 2),
        (src("Estonia", "TalTech", "c"), 3), (src("Ireland", "ATU", "d"), 4),
        (src("Hungary", "SH", "e"), 5), (src("Ireland", "NCI", "f"), 6),
    ]
    grouped = bot.group_by_country_uni(items)
    assert list(grouped) == ["Ireland", "Hungary", "Estonia", "UK", "Narnia"]
    assert list(grouped["Ireland"]) == ["ATU", "NCI"]


def sample_digest(board_due=True):
    act = [("Erasmus Mundus (multi-country)", "CYBERSURE", "CYBERSURE: the page says OPEN now.", "https://cybersure-master.eu/")]
    changes = {"u1": {"src": src("Estonia", "TalTech", "Admissions", "https://taltech.ee/en/admission/"),
                      "items": [("Applications for the September 2027 intake are now open.", True)]}}
    board = [
        (src("UK", "RGU", "Fees", "https://rgu"), {"Fees": ["GBP 19,630 per year"]}),
        (src("Ireland", "ATU", "Programme", "https://atu"), {"Status": ["Application deadline: 2 Oct 2026"], "Intake": ["Postgraduate 2027/28 intake"]}),
        (src("Hungary", "SH", "Embassy", "https://hu"), {}),
    ]
    return bot.build_digest(date(2026, 11, 22), 3, 4, act, changes, [], [], board, board_due,
                            [(src("Finland", "Turku", "Guide", "https://utu"), "HTTP 404")],
                            ["Germany and the Netherlands: not researched yet."])


def test_digest_is_organised_country_then_university():
    d = sample_digest()
    assert d.index("ACT NOW") < d.index("WHAT CHANGED") < d.index("DETAILS BY COUNTRY")
    board = d[d.index("DETAILS BY COUNTRY"):]
    assert board.index("== IRELAND ==") < board.index("== HUNGARY ==") < board.index("== UK ==")
    ire = board[board.index("== IRELAND =="):board.index("== HUNGARY ==")]
    assert "ATU" in ire and "\n    Application deadline: 2 Oct 2026" in ire and "https://atu" in ire
    assert "Status: Application deadline" not in d, "labels must not be doubled"
    assert "Intake: Postgraduate 2027/28 intake" in ire
    assert "(no dates or amounts found on this page yet)" in board
    assert "FIRST RUN BASELINE" not in d
    assert "Finland | Turku | Guide: HTTP 404" in d
    assert "NOT MONITORED YET" in d


def test_board_is_left_out_when_not_due():
    d = sample_digest(board_due=False)
    assert "DETAILS BY COUNTRY" not in d and "NOT MONITORED" not in d


def test_long_message_splits_at_country_blocks():
    parts = [f"== COUNTRY {i} ==\n" + "\n".join(f"  line {j} " + "x" * 60 for j in range(30)) + "\n" for i in range(6)]
    chunks = bot.split_message("".join(parts), limit=3800)
    assert len(chunks) >= 2 and all(len(c) <= 3900 for c in chunks)
    assert "".join(chunks) == "".join(parts)


# ---------------------------------------------------------------- reminders
def test_reminders_fire_on_exact_days_once():
    dls = [{"name": "Test deadline", "date": "2027-01-04", "kind": "deadline", "approx": False, "url": "u"}]
    r, _, _ = bot.due_reminders(dls, date(2026, 12, 28), {})
    assert len(r) == 1 and "in 7 days" in r[0][1]
    assert bot.due_reminders(dls, date(2026, 12, 28), {r[0][0]: "x"})[0] == []
    assert bot.due_reminders(dls, date(2026, 12, 29), {})[0] == []


def test_open_notice_depends_on_what_the_page_says():
    dls = [{"name": "Window opens", "date": "2026-11-16", "kind": "opens", "approx": False, "url": "u"}]
    _, o, _ = bot.due_reminders(dls, date(2026, 11, 21), {}, open_urls=set())
    assert len(o) == 1 and "does not say it is open yet" in o[0][1]
    _, o2, _ = bot.due_reminders(dls, date(2026, 11, 21), {}, open_urls={"u"})
    assert len(o2) == 1 and "OPEN now" in o2[0][1]


# ---------------------------------------------------------------- notifications
def test_nothing_configured_means_no_channels():
    clear_env()
    assert bot.channels_configured() == []
    assert bot.send_telegram("x") is None and bot.send_email("s", "b") is None


def test_email_settings_strip_spaces_and_default_gmail():
    clear_env()
    os.environ.update({"EMAIL_TO": "me@example.com", "SMTP_USER": "me@gmail.com",
                       "SMTP_PASSWORD": "abcd efgh ijkl mnop"})
    cfg = bot.email_settings()
    assert cfg["password"] == "abcdefghijklmnop"
    assert cfg["host"] == "smtp.gmail.com" and cfg["port"] == 465 and cfg["from"] == "me@gmail.com"
    clear_env()


def test_email_is_built_and_sent_through_smtp():
    clear_env()
    os.environ.update({"EMAIL_TO": "me@example.com", "SMTP_USER": "me@gmail.com", "SMTP_PASSWORD": "pw"})
    with mock.patch("bot.smtplib.SMTP_SSL") as smtp:
        ok = bot.send_email("Subject here", "Body here")
    assert ok is True
    conn = smtp.return_value.__enter__.return_value
    conn.login.assert_called_once_with("me@gmail.com", "pw")
    msg = conn.send_message.call_args[0][0]
    assert msg["Subject"] == "Subject here" and msg["To"] == "me@example.com"
    clear_env()


def test_one_channel_failing_does_not_block_the_other():
    clear_env()
    os.environ.update({"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1",
                       "EMAIL_TO": "me@example.com", "SMTP_USER": "me@gmail.com", "SMTP_PASSWORD": "pw"})
    with mock.patch("bot.requests.post", side_effect=bot.requests.RequestException()), \
         mock.patch("bot.smtplib.SMTP_SSL"):
        res = bot.notify("s", "b")
    assert res["telegram"] is False and res["email"] is True
    clear_env()


def test_subject_lines():
    assert bot.build_subject(3, 0, 0) == "Opportunity Watcher: 3 to act on"
    assert "new programme" in bot.build_subject(0, 1, 0)
    assert "applications update" in bot.build_subject(0, 0, 0, board=True)


# ---------------------------------------------------------------- wizard helpers
def test_parse_chat_id_picks_latest():
    data = {"result": [{"update_id": 1, "message": {"chat": {"id": 111}}},
                       {"update_id": 2, "message": {"chat": {"id": 222}}}]}
    assert setup_wizard.parse_chat_id(data) == "222"
    assert setup_wizard.parse_chat_id({"result": []}) is None


def test_write_env_roundtrip_and_permissions():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".env"
        setup_wizard.write_env(p, {"TELEGRAM_BOT_TOKEN": "tok", "EMAIL_TO": "me@example.com", "SMTP_PORT": ""})
        text = p.read_text()
        assert "TELEGRAM_BOT_TOKEN=tok" in text and "SMTP_PORT" not in text
        assert oct(p.stat().st_mode & 0o777) == "0o600"


def test_wizard_sets_one_env_file_secret():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".env"
        p.write_text("TELEGRAM_BOT_TOKEN=tok\nTELEGRAM_CHAT_ID=1\n")
        calls = []

        def fake_run(cmd, **kw):
            calls.append((cmd, kw.get("input")))
            return mock.Mock(returncode=0)

        with mock.patch("setup_wizard.shutil.which", return_value="/usr/bin/gh"), \
             mock.patch("setup_wizard.subprocess.run", side_effect=fake_run):
            assert setup_wizard.push_github_secret(p) is True
    assert calls[-1][0] == ["gh", "secret", "set", "ENV_FILE"]
    assert "TELEGRAM_BOT_TOKEN=tok" in calls[-1][1]


def test_loop_survives_a_crash_and_stops_at_max_runs():
    calls = []

    def flaky(args):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return 0

    with mock.patch("bot.run", side_effect=flaky), mock.patch("bot.time.sleep"):
        assert bot.loop(None, 3, max_runs=3) == 0
    assert len(calls) == 3


# ---------------------------------------------------------------- application status
TODAY = date(2026, 11, 22)


def test_first_date_parses_both_orders():
    assert bot.first_date("closes on 15 January 2026, 2pm") == date(2026, 1, 15)
    assert bot.first_date("Applications open November 16th. 2026 from 09:00") == date(2026, 11, 16)
    assert bot.first_date("no date here") is None


def test_status_open_from_real_cybersure_wording():
    lines = ["Application is open for intake 2027",
             "Applications open November 16th. 2026 from 09:00 AM (GMT +1) and will be closed by January 4th. 2027 23:59 PM (GMT +1)."]
    assert bot.application_status(lines, TODAY) == "OPEN"
    assert "January 4th. 2027" in bot.deadline_text(lines, TODAY)


def test_status_not_open_yet_from_real_hungary_wording():
    lines = ["The call for 2027/2028 has not yet been published, therefore currently there is NO OPEN APPLICATION."]
    assert bot.application_status(lines, TODAY) == "NOT OPEN YET"


def test_future_opening_date_is_not_open():
    assert bot.application_status(["Applications open on 1 February 2027 for the autumn intake"], TODAY) == "NOT OPEN YET"
    assert bot.application_status(["Applications open 1 February 2027 for the autumn intake"], TODAY) == "NOT OPEN YET"


def test_a_deadline_in_the_same_line_does_not_make_it_not_open():
    line = "Applications for the 2027/2028 academic year are now open on the portal. The deadline is 15 January 2027."
    assert bot.application_status([line], TODAY) == "OPEN"
    assert bot.application_status(["Applications are now open. Apply by 1 April 2027."], TODAY) == "OPEN"
    assert bot.deadline_text([line], TODAY) == "15 January 2027"


def test_old_announcements_are_ignored():
    lines = ["Application is NOW OPEN! Application deadline: 15 January 2025"]
    assert bot.application_status(lines, TODAY) == "UNKNOWN"
    assert bot.deadline_text(lines, TODAY) is None


def test_past_deadlines_from_the_last_cycle_are_not_shown():
    assert bot.deadline_text(["The application deadline for the 2026/2027 academic year was 15 January 2026."], TODAY) is None
    assert bot.deadline_text(["Application deadline: 2 Oct 2026, 23:59:59"], TODAY) is None


def test_deadline_is_trimmed_to_the_date():
    lines = ["Applications open November 16th. 2026 from 09:00 AM (GMT +1) and will be closed by January 4th. 2027 23:59 PM (GMT +1)."]
    d = bot.deadline_text(lines, TODAY)
    assert d.startswith("January 4th. 2027") and "Applications open" not in d
    assert bot.deadline_text(["Application deadline: 1 April 2027"], TODAY) == "1 April 2027"


def test_generic_apply_now_button_does_not_mean_open():
    assert bot.application_status(["Apply now to join our community of students"], TODAY) == "UNKNOWN"


def test_status_closed():
    assert bot.application_status(["Applications for the September 2026 intake are closed"], TODAY) == "CLOSED"


def test_limerick_spring_line_is_open():
    assert bot.application_status(
        ["New opportunities for postgraduate study at UL as Spring 2027 applications open"], TODAY) == "OPEN"


def apps_sample():
    dls = [
        {"name": "CYBERSURE deadline", "date": "2027-01-04", "kind": "deadline", "approx": False, "url": "https://cs", "country": "E", "university": "CYBERSURE"},
        {"name": "TalTech opens", "date": "2027-02-01", "kind": "opens", "approx": True, "url": "https://tt", "country": "Estonia", "university": "TalTech"},
        {"name": "TalTech deadline", "date": "2027-04-01", "kind": "deadline", "approx": True, "url": "https://tt", "country": "Estonia", "university": "TalTech"},
    ]
    s1 = {"country": "Estonia", "university": "TalTech (Tallinn)", "label": "Admissions", "url": "https://tt", "apply_url": "https://tt/apply"}
    s2 = {"country": "Erasmus Mundus (multi-country)", "university": "CYBERSURE (NTNU)", "label": "Official site", "url": "https://cs"}
    s3 = {"country": "Ireland", "university": "ATU", "label": "Programme", "url": "https://atu"}
    s4 = {"country": "UK", "university": "RGU", "label": "Programme", "url": "https://rgu"}
    return [
        bot.build_application_entry(s1, "NOT OPEN YET", None, dls, TODAY),
        bot.build_application_entry(s4, "CLOSED", None, dls, TODAY),
        bot.build_application_entry(s2, "OPEN", "closed by January 4th. 2027 23:59 (GMT +1)", dls, TODAY),
        bot.build_application_entry(s3, "UNKNOWN", None, dls, TODAY),
    ]


def test_dashboard_lists_open_first_with_days_left_and_apply_link():
    text = "\n".join(bot.render_applications(apps_sample()))
    order = [text.index(x) for x in ("[OPEN]", "[NOT OPEN YET]", "[UNKNOWN]", "[CLOSED]")]
    assert order == sorted(order), "open first, closed last"
    assert "CYBERSURE (NTNU) | Official site (Erasmus Mundus (multi-country))" in text
    assert "(43 days left)" in text
    assert "Expected to open about: 2027-02-01 (approximate, confirm)" in text
    assert "Apply: https://tt/apply" in text, "apply_url overrides the page url"
    assert "Deadline (approximate, confirm): 2027-04-01" in text


def test_page_deadline_sets_days_left_and_sort_order():
    a = bot.build_application_entry({"country": "Hungary", "university": "SH", "label": "x", "url": "u1"},
                                    "OPEN", "15 January 2027", [], TODAY)
    b = bot.build_application_entry({"country": "Ireland", "university": "ATU", "label": "x", "url": "u2"},
                                    "OPEN", "1 April 2027", [], TODAY)
    assert a["days_left"] == 54 and b["days_left"] == 130
    assert [x["src"]["university"] for x in bot.sort_applications([b, a])] == ["SH", "ATU"]


def test_detect_delivery():
    assert bot.detect_delivery(["Delivery: Campus - classes take place face-to-face on campus"]) == "on-campus"
    assert bot.detect_delivery(["This 100% online programme has live evening lectures"]) == "online"
    assert bot.detect_delivery(["Full-time on-campus students attend lectures. Part-time online students do not."]) == "mixed"
    assert bot.detect_delivery(["The MSc covers networks and security."]) is None


def test_online_and_blended_sources_are_skipped_when_on_campus_only():
    bot.ON_CAMPUS_ONLY = True
    assert bot.source_allowed({"mode": "on-campus"}) and bot.source_allowed({"mode": "unknown"})
    assert not bot.source_allowed({"mode": "online"}) and not bot.source_allowed({"mode": "hybrid"})
    assert not bot.source_allowed({"mode": "on-campus", "enabled": False})
    bot.ON_CAMPUS_ONLY = False
    try:
        assert bot.source_allowed({"mode": "online"})
    finally:
        bot.ON_CAMPUS_ONLY = True


def test_study_line_shows_mode_place_duration_and_confidence():
    verified = {"mode": "on-campus", "mode_verified": True, "location": "Letterkenny", "duration": "1 year full-time"}
    assert bot.study_line(verified) == "ON CAMPUS | Letterkenny | 1 year full-time"
    assert "(expected, confirm)" in bot.study_line({"mode": "on-campus", "location": "Tallinn"})
    assert bot.study_line({"mode": "unknown"}) == "MODE NOT VERIFIED"
    assert bot.study_line({"mode": "n/a"}) is None and bot.study_line({}) is None


def test_dashboard_shows_study_fee_and_online_warnings():
    s1 = {"country": "Ireland", "university": "ATU", "label": "Programme", "url": "https://a", "mode": "on-campus",
          "mode_verified": True, "location": "Letterkenny", "duration": "1 year full-time", "fee": "EUR 14,000 a year"}
    s2 = {"country": "Ireland", "university": "NCI", "label": "Apply", "url": "https://n", "mode": "on-campus",
          "mode_note": "Apply for the FULL-TIME stream."}
    s3 = {"country": "Ireland", "university": "UL", "label": "GPS", "url": "https://u", "mode": "unknown"}
    apps = [bot.build_application_entry(s1, "OPEN", None, [], TODAY, "mixed"),
            bot.build_application_entry(s2, "OPEN", None, [], TODAY, "mixed"),
            bot.build_application_entry(s3, "OPEN", None, [], TODAY, "online")]
    text = "\n".join(bot.render_applications(apps))
    assert "Study: ON CAMPUS | Letterkenny | 1 year full-time" in text and "Fee: EUR 14,000 a year" in text
    assert "Check: the page also mentions online or blended study" in text
    assert "Note: Apply for the FULL-TIME stream." in text
    assert "WARNING: this page's wording suggests ONLINE study" in text and "Study: MODE NOT VERIFIED" in text


def test_digest_puts_applications_first_after_act_now():
    act = [("E", "CYBERSURE", "now open", "https://cs")]
    d = bot.build_digest(TODAY, 4, 4, act, {}, [], [], [], False, [], [], apps_sample(), True)
    assert d.index("ACT NOW") < d.index("APPLICATIONS (September 2027 intake)")
    d2 = bot.build_digest(TODAY, 4, 4, [], {}, [], [], [], False, [], [], apps_sample(), False)
    assert "APPLICATIONS (September 2027 intake)" not in d2


# ---------------------------------------------------------------- config
def test_config_files_are_valid_and_organised():
    cfg = bot.load_json(bot.SOURCES_FILE, {})
    sources = cfg["sources"]
    assert sources and all(s.get("country") and s.get("university") and s.get("label") and s.get("url") for s in sources)
    urls = [s["url"] for s in sources]
    assert len(urls) == len(set(urls)), "duplicate URLs"
    countries = {s["country"] for s in sources}
    assert countries <= set(bot.COUNTRY_ORDER), f"unlisted countries: {countries - set(bot.COUNTRY_ORDER)}"
    assert {"UK", "Estonia", "Hungary", "Finland", "Czech Republic", "Ireland"} <= countries
    assert not any("scholarshipportal" in u or "mastersportal" in u for u in urls), "blocked sites must stay disabled"
    assert all(s.get("enabled") is False for s in cfg["disabled_sources"])
    dls = bot.load_json(bot.DEADLINES_FILE, {})["deadlines"]
    assert dls and all(d.get("country") and d.get("university") for d in dls)
    assert bot.load_json(bot.SETTINGS_FILE, {}).get("exclude_uk") is False
    assert bot.load_json(bot.SETTINGS_FILE, {}).get("on_campus_only") is True
    apply_pages = [s for s in sources if s.get("apply")]
    assert all(s.get("mode") in ("on-campus", "unknown", "n/a") for s in apply_pages), "no online programme may be an application page"
    assert all(s.get("location") and s.get("duration") for s in apply_pages if s.get("mode") != "n/a"), "every programme needs a place and a duration"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"\n{len(tests)} tests passed")
