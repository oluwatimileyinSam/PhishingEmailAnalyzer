# Email Phishing Analyzer and File Scanner

A defensive security toolkit written in Python. It checks emails and files for signs of phishing and malware, watches a test mailbox for risky changes, and shows the results on a small web dashboard. It warns people and gives advice. It never blocks or deletes anything.

![Dashboard](docs/images/dashboard.png)

## What it does

1. Email analyzer: scores a saved email and explains why. It checks sender verification, lookalike senders, bad links, pressure wording and risky attachments.
2. File scanner: checks any file by its real type, name, PDF actions, script patterns, Office macros and archive contents. An optional VirusTotal lookup sends only the file hash.
3. Mailbox watcher: reads a test Outlook mailbox with read only permissions. It reports risky mailbox rules, checks new mail and attachments, and spots clone phishing. Alerts go to Telegram.
4. Web dashboard: watcher status, alert history, and pages to scan an email or a file.

| Email scan | File scan |
| --- | --- |
| ![Email scan](docs/images/email_scan.png) | ![File scan](docs/images/file_scan.png) |

![Telegram alert](docs/images/telegram_alert.png)

## Quick start

```
git clone https://github.com/YOUR_USERNAME/email-phishing-analyzer.git
cd email-phishing-analyzer
python3 -m venv venv
source venv/bin/activate
python3 -m pip install -r requirements.txt
```

Create a file named .env with a password and a secret key:

```
SECRET_KEY=a long random value
APP_PASSWORD=a password of at least 16 characters
```

Make the key with `python3 -c "import secrets; print(secrets.token_hex(32))"`. The .env file is ignored by Git.

Start the web page:

```
python3 app.py
```

Open http://127.0.0.1:5001 and log in. To see the dashboard with fake data:

```
python3 make_demo_data.py
WATCHER_DB=demo.db python3 app.py
```

Command line:

```
python3 analyzer.py samples/bank_change.eml
python3 make_test_files.py
python3 file_scanner.py file_samples/report.pdf
```

## More

1. [What it checks](docs/checks.md): every check, the scoring and example output.
2. [Mailbox watcher](docs/watcher.md): setup, settings and usage.
3. [Limits and safety](docs/security.md)
4. [Running it on shared hosting](docs/deploy.md)

## Honest limits

This is one layer of defense, not a full antivirus. The checks are rule based, so some safe items are flagged and some attacks are missed. Only test files and a test mailbox should be used. Read docs/security.md before you trust it with anything real.