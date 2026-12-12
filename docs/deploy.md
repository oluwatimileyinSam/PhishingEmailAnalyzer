# Running it on shared hosting

The dashboard can run on shared hosting that offers cPanel "Setup Python App" (Phusion Passenger). `passenger_wsgi.py` is the entry file. It loads the Flask app as `application`, which is the name Passenger looks for.

Never run `python3 app.py` on a server. That starts Flask's debug server, which is only for your own machine.

## Steps

1. Upload the project folder to your hosting account, for example `~/PhishingEmailAnalyzer`. Leave out `venv/`, `.env`, `*.db` and `token_cache.json`.
2. In cPanel open Setup Python App > Create Application.
    1. Python version: 3.10 or newer.
    2. Application root: `PhishingEmailAnalyzer`.
    3. Application URL: the domain or subdomain you want.
    4. Application startup file: `passenger_wsgi.py`.
    5. Application entry point: `application`.
3. Copy the "source" command cPanel shows at the top, run it in the cPanel Terminal, then install the packages:

        pip install -r requirements.txt

4. Create `.env` in the application root with a new key and password. Do not reuse the ones from your own machine:

        SECRET_KEY=a long random value
        APP_PASSWORD=a password of at least 16 characters
        APP_ENV=production

    `APP_ENV=production` turns on secure cookies and HSTS, so the site must use HTTPS. Turn on AutoSSL in cPanel first.

5. Lock the file down:

        chmod 600 .env

6. Press Restart in Setup Python App and open the URL. You should get the login page.

## Mailbox watcher on the server

1. Add `MS_CLIENT_ID`, `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` to the same `.env`.
2. Sign in once from the cPanel Terminal with `python3 show_rules.py`.
3. In cPanel > Cron Jobs, run it every 5 minutes. Use the Python path from the "source" command:

        cd ~/PhishingEmailAnalyzer && ~/virtualenv/PhishingEmailAnalyzer/3.11/bin/python3 watcher.py --quiet

    The version folder (3.11 here) must match the one you picked.

## Updating

Upload the changed files, then press Restart. Your `.env`, `watcher.db` and `token_cache.json` stay as they are.

## If it does not start

1. "Set SECRET_KEY and APP_PASSWORD in the .env file": the `.env` file is missing or in the wrong folder. It must sit next to `app.py`.
2. 500 error or blank page: read `stderr.log` in the application root.
3. ModuleNotFoundError: run the "source" command again, then `pip install -r requirements.txt`.