# Limits and safety

Read this before you point the tool at anything real.

## What it will never do

1. It never blocks, moves or deletes an email or file. It only warns and advises.
2. It never opens, runs or unpacks a file. Archives are listed, not extracted. Files are read as bytes in memory.
3. It never uploads a file to VirusTotal. Only the SHA256 hash is sent, and only when you add `--vt` or tick the box on the scan page.
4. It never changes a mailbox. The Microsoft Graph app asks for two read only permissions: `Mail.Read` and `MailboxSettings.Read`.

## Secrets

All keys and passwords live in a `.env` file, which Git ignores. Nothing secret is in the code.

| Setting | Used for |
| --- | --- |
| SECRET_KEY | Signs the web login session |
| APP_PASSWORD | Web dashboard password (16 characters or more) |
| VT_API_KEY | VirusTotal hash lookups (optional) |
| MS_CLIENT_ID | Microsoft Graph app for the mailbox watcher |
| TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID | Telegram alerts |

The Microsoft sign in token is cached in `token_cache.json`, which Git also ignores. Delete it to sign out.

## Web dashboard protections

1. Login required on every page. The app will not start without SECRET_KEY and APP_PASSWORD.
2. Password compared in constant time, with a 1 second delay after a wrong password to slow guessing.
3. Uploads capped at 10 MB.
4. Security headers on every response: Content-Security-Policy, X-Frame-Options DENY, X-Content-Type-Options nosniff, Referrer-Policy no-referrer.
5. With `APP_ENV=production`: secure cookies and HSTS. Always run it behind HTTPS in that mode.

## Limits

1. Rule based. Some safe emails and files get flagged, and some attacks get missed. A new trick with no rule will score low.
2. It trusts the Authentication-Results header written by the receiving mail server. A saved .eml from an unknown source could have a forged header.
3. The sender IP is the first outside IP in the Received headers. Attackers can add fake Received lines below the real ones, so check it against the headers your own server added.
4. Password protected archives cannot be checked inside. They get points for that alone.
5. A clean VirusTotal result only means no vendor knows the hash yet. New malware often has no detections.
6. Not a replacement for antivirus, a mail gateway or a SIEM. It is one extra layer and a learning tool.

## Safe use

1. Use the samples in `samples/` and the test files from `make_test_files.py`. They are harmless.
2. Connect the watcher to a test mailbox only, never a work or personal inbox.
3. Never open a real suspicious attachment on your own machine. Hash it and look the hash up instead.
4. Do not share reports from real emails. They contain names, addresses and URLs.