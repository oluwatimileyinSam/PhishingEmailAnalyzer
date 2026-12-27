# Mailbox watcher

The watcher reads a test Outlook mailbox through Microsoft Graph and sends alerts to Telegram. It does two jobs:

1. Inbox rules: reports new, changed or removed rules. Attackers who take over a mailbox often add a rule that forwards, deletes or hides mail so the owner never sees replies or bank messages.
2. New mail: scans each new email with the email analyzer, scans its attachments with the file scanner, and checks if it is a clone of an earlier email.

It only reads. It never changes a rule or a message.

## Setup

### 1. Microsoft app registration

1. Sign in to the Microsoft Entra admin center (entra.microsoft.com) with the test account.
2. App registrations > New registration. Supported account types: personal Microsoft accounts.
3. Authentication > Allow public client flows: Yes. This turns on the device code sign in.
4. API permissions > Add > Microsoft Graph > Delegated: `Mail.Read` and `MailboxSettings.Read`.
5. Copy the Application (client) ID into `.env`:

        MS_CLIENT_ID=your client id

### 2. Telegram bot

1. In Telegram, message @BotFather, send `/newbot` and copy the token into `.env`:

        TELEGRAM_BOT_TOKEN=your bot token

2. Open your new bot, press Start and send it any message.
3. Run `python3 telegram_setup.py`. It prints your chat id. Add it to `.env`:

        TELEGRAM_CHAT_ID=your chat id

### 3. First sign in

    python3 show_rules.py

It prints a code and a Microsoft link. Open the link, enter the code and sign in with the test account. The sign in is saved in `token_cache.json` (file mode 600, ignored by Git). The script then lists the inbox rules.

## Usage

One check, with a full report:

    python3 watcher.py

Every 5 minutes with cron (Mac or Linux). Run `crontab -e` and add:

    */5 * * * * cd /path/to/PhishingEmailAnalyzer && venv/bin/python3 watcher.py --quiet

Each run prints a summary line like `rules=3 new_mail=1 alerts_sent=1 waiting=0` and writes it to `watcher.log`. A lock file stops two runs overlapping. The two jobs can also run on their own: `python3 rule_watcher.py` and `python3 mail_watcher.py`.

## First run

The first run saves a baseline and does not alert on everything already there:

1. Rules: all current rules are saved. Only rules scoring 30 or more alert on the first run.
2. Mail: the latest 25 emails are saved as history for clone checks. Only mail that arrives after that is scanned.

## Rule checks

| Check | Points |
| --- | --- |
| Forwards or redirects mail to another address | 50 |
| Permanently deletes mail | 50 |
| Deletes mail | 40 |
| Moves mail to a folder people rarely check (Deleted Items, Junk, RSS Feeds) | 35 |
| Targets mail about money or security (bank, invoice, password, wire) | 20 |
| Applies to every message | 20 |
| Marks hidden mail as read | 10 |

Alerts: a new or changed rule with any warning, and every removed rule (INFO).

## Mail checks

1. Email analyzer checks (see [What it checks](checks.md)).
2. Each attachment goes through the file scanner. The email takes the higher of the two scores.
3. Clone phishing: the body is compared with recent emails. If it copies an earlier email but comes from a different domain (35 points), a different address (20), or the same sender with links to new domains (30), it is flagged. Replies are skipped.

Emails that score 30 or more send a Telegram alert. Every alert is also saved for the dashboard. Domains, links and IPs in alerts are defanged. Attachment names are left as they are.

## When something goes wrong

| Message | Fix |
| --- | --- |
| Set MS_CLIENT_ID in the .env file | Add the client id from the app registration |
| The saved sign in is missing or expired | Run `python3 show_rules.py` to sign in again. The watcher also sends one Telegram warning a day about this. |
| Microsoft rejected the token | Delete `token_cache.json` and sign in again |
| Permission missing | Check the two API permissions on the app registration |
| Another run is still active. Skipped. | Normal when a run takes longer than 5 minutes |

If Telegram is down, alerts wait in the database and are sent on the next run.