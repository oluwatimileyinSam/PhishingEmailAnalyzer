# Email Threat Analyzer

[![tests](https://github.com/oluwatimileyinSam/PhishingEmailAnalyzer/actions/workflows/tests.yml/badge.svg)](https://github.com/oluwatimileyinSam/PhishingEmailAnalyzer/actions/workflows/tests.yml)

A defensive security toolkit written in Python. It checks emails and files for signs of phishing and malware, watches a test Outlook mailbox for risky changes, sends alerts to Telegram, and shows results on a small web dashboard. It warns and advises. It never blocks or deletes anything.

![Dashboard](docs/images/dashboard.png)

## What it does

1. Email analyzer: scores a saved email (.eml) and explains why. It checks SPF, DKIM and DMARC results, lookalike senders, Reply-To mismatches, bad links, pressure wording and risky attachments. It also pulls out the IOCs for a ticket, tags the email with MITRE ATT&CK techniques and can save the result as a text report.
2. File scanner: checks any file by its real type, name, PDF actions, script patterns, Office macros and archive contents. An optional VirusTotal lookup sends only the file hash, never the file.
3. Mailbox watcher: reads a test Outlook mailbox through Microsoft Graph with read only permissions. It reports risky inbox rules (a common sign of account takeover), checks new mail and attachments, and spots clone phishing. Alerts go to Telegram.
4. Web dashboard: watcher status, alert history, and pages to scan an email or a file. Login protected.

| Email scan | File scan |
| --- | --- |
| ![Email scan](docs/images/email_scan.png) | ![File scan](docs/images/file_scan.png) |

![Telegram alert](docs/images/telegram_alert.png)

## Quick start

    git clone https://github.com/oluwatimileyinSam/PhishingEmailAnalyzer.git
    cd PhishingEmailAnalyzer
    python3 -m venv venv
    source venv/bin/activate
    python3 -m pip install -r requirements.txt

Create a file named .env with a password and a secret key:

    SECRET_KEY=a long random value
    APP_PASSWORD=a password of at least 16 characters

Make the key with `python3 -c "import secrets; print(secrets.token_hex(32))"`. The .env file is ignored by Git.

Start the web page:

    python3 app.py

Open http://127.0.0.1:5001 and log in. To see the dashboard with fake data:

    python3 make_demo_data.py
    WATCHER_DB=demo.db python3 app.py

Command line:

    python3 analyzer.py samples/bank_change.eml
    python3 analyzer.py samples/link_phish.eml --report
    python3 analyzer.py samples/link_phish.eml --raw
    python3 analyzer.py samples/reported_phish.eml
    python3 make_test_files.py
    python3 file_scanner.py file_samples/report.pdf

## IOC extraction, MITRE tags and reports

Every email scan ends with a MITRE ATT&CK section and an IOC block ready to paste into a ticket:

1. Sender IP: the first outside IP in the Received headers, read from the bottom up. Private ranges (10.x, 172.16-31.x, 192.168.x, 127.x) are skipped.
2. Domains: from the From, Reply-To and Return-Path headers and every link.
3. URLs: every link in the email body.
4. Attachment SHA256: one hash per attachment, ready for a VirusTotal search.

Links, domains and IPs in the report are defanged (`https://evil.example` becomes `hxxps[://]evil[.]example`), so nobody can click a phishing link from a ticket by mistake. Add `--raw` when you need the live values for a lookup. Do not paste raw output into a ticket or chat. Telegram alerts and the web scan page are defanged too, because Telegram turns any domain into a tappable link.

Reported emails: when staff forward a suspicious email as an attachment, the tool scans the attached email too and shows the result with the highest score.

MITRE ATT&CK tags:

1. T1566.001 Phishing: Spearphishing Attachment, when an attachment check fires.
2. T1566.002 Phishing: Spearphishing Link, when a link or password check fires.

Add `--report` to save the full result to `reports/<email name>_<date>_<time>.txt`. The reports folder is ignored by Git.

Example from `python3 analyzer.py samples/link_phish.eml`:

    MITRE ATT&CK:
      T1566.001  Phishing: Spearphishing Attachment
      T1566.002  Phishing: Spearphishing Link

    ===== IOCs (copy into ticket) =====
    Sender IP: 203[.]0[.]113[.]45
    Domains:
      northwindbank[.]example
      northwind-secure[.]example
    URLs:
      hxxp[://]198[.]51[.]100[.]23/login
      hxxps[://]www[.]northwindbank[.]example/login
    Attachment SHA256:
      a13a5c284de182861e003fbb219adb3ef1f128fad8e3e81fe3eb6287ff68bf23  Statement_Nov.pdf.exe
    ===================================

## Running tests

82 unit tests cover the email analyzer (using the sample emails in samples/), the file scanner, the Telegram alert text and the web scan page. VirusTotal and Telegram are mocked, so no API key or network is needed. GitHub Actions runs them on every push.

    python3 -m unittest discover -s tests -v

## More

1. [What it checks](docs/checks.md): every check, the scoring and example output.
2. [Mailbox watcher](docs/watcher.md): setup, settings and usage.
3. [Limits and safety](docs/security.md)
4. [Running it on shared hosting](docs/deploy.md)

## Skills shown

Phishing analysis, email header analysis (SPF, DKIM, DMARC), IOC extraction and defanging, MITRE ATT&CK mapping, malware file triage, Microsoft Graph API, inbox rule monitoring, alerting with Telegram, Flask, SQLite, secure secret handling with environment variables.

## Honest limits

This is one layer of defense, not a full antivirus. The checks are rule based, so some safe items are flagged and some attacks are missed. Only test files and a test mailbox should be used. Read docs/security.md before you trust it with anything real.

## License

MIT. See [LICENSE](LICENSE).

## Author

Oluwatimileyin Fagoyinbo | [LinkedIn](https://linkedin.com/in/oluwatimileyin-fagoyinbo-b08885247)
