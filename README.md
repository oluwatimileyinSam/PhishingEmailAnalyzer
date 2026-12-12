# Email Threat Analyzer

A defensive security toolkit written in Python. It checks emails and files for signs of phishing and malware, watches a test Outlook mailbox for risky changes, sends alerts to Telegram, and shows results on a small web dashboard. It warns and advises. It never blocks or deletes anything.

![Dashboard](docs/images/dashboard.png)

## What it does

1. Email analyzer: scores a saved email (.eml) and explains why. It checks SPF, DKIM and DMARC results, lookalike senders, Reply-To mismatches, bad links, pressure wording and risky attachments.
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
    python3 make_test_files.py
    python3 file_scanner.py file_samples/report.pdf

## More

1. [What it checks](docs/checks.md): every check, the scoring and example output.
2. [Mailbox watcher](docs/watcher.md): setup, settings and usage.
3. [Limits and safety](docs/security.md)
4. [Running it on shared hosting](docs/deploy.md)

## Skills shown

Phishing analysis, email header analysis (SPF, DKIM, DMARC), malware file triage, Microsoft Graph API, inbox rule monitoring, alerting with Telegram, Flask, SQLite, secure secret handling with environment variables.

## Honest limits

This is one layer of defense, not a full antivirus. The checks are rule based, so some safe items are flagged and some attacks are missed. Only test files and a test mailbox should be used. Read docs/security.md before you trust it with anything real.

## Author

Oluwatimileyin Fagoyinbo | [LinkedIn](https://linkedin.com/in/oluwatimileyin-fagoyinbo-b08885247)
