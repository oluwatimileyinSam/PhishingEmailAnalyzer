#!/usr/bin/env python3
"""Setup wizard: asks for your Telegram and email details, saves them to .env,
sends a test message to each channel, and can copy the values to GitHub secrets.

Run:  python setup_wizard.py
Nothing you type is printed back. Secrets stay in .env on your computer.
"""
import getpass
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

import bot

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
ENV_ORDER = [
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "EMAIL_TO", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM", "SMTP_HOST", "SMTP_PORT",
]


def ask(prompt, default="", secret=False):
    shown = f"{prompt} [{default}]: " if default else f"{prompt}: "
    value = (getpass.getpass(shown) if secret else input(shown)).strip()
    return value or default


def yes(prompt, default=True):
    d = "Y/n" if default else "y/N"
    v = input(f"{prompt} ({d}): ").strip().lower()
    return default if not v else v.startswith("y")


def parse_chat_id(data):
    """Pick the most recent chat id from a Telegram getUpdates response."""
    chat_id = None
    for upd in (data or {}).get("result", []):
        for key in ("message", "channel_post", "edited_message", "my_chat_member"):
            chat = (upd.get(key) or {}).get("chat")
            if chat and "id" in chat:
                chat_id = str(chat["id"])
    return chat_id


def write_env(path, values):
    lines = ["# Created by setup_wizard.py. Never commit this file."]
    for k in ENV_ORDER:
        if values.get(k):
            lines.append(f"{k}={values[k]}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def telegram_get_me(token):
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15)
        return r.json().get("result") if r.status_code == 200 else None
    except requests.RequestException:
        return None


def wait_for_chat_id(token, seconds=120):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15)
            cid = parse_chat_id(r.json()) if r.status_code == 200 else None
            if cid:
                return cid
        except requests.RequestException:
            pass
        time.sleep(3)
    return None


def setup_telegram(values):
    print("\n--- Telegram ---")
    print("1. In Telegram, open @BotFather and send /newbot. Pick a name.")
    print("2. Copy the token it gives you (looks like 123456:ABC...).")
    token = ask("Paste the bot token (nothing will show while you paste)", secret=True)
    me = telegram_get_me(token) if token else None
    if not me:
        print("That token did not work. Skipping Telegram. Run the wizard again to retry.")
        return
    print(f"Token works. Your bot is @{me.get('username')}.")
    print(f"3. Open your bot (t.me/{me.get('username')}), press Start, and send the word: hi")
    input("Press Enter after you sent the message...")
    print("Looking for your message (up to 2 minutes)...")
    cid = wait_for_chat_id(token)
    if not cid:
        cid = ask("Could not find it automatically. Type your chat id if you know it, or press Enter to skip")
    if cid:
        values["TELEGRAM_BOT_TOKEN"], values["TELEGRAM_CHAT_ID"] = token, cid
        print("Telegram saved.")
    else:
        print("Skipping Telegram.")


def setup_email(values):
    print("\n--- Email (Gmail works best) ---")
    print("Gmail needs an app password, not your normal password.")
    print("1. Turn on 2-Step Verification on your Google account.")
    print("2. Open https://myaccount.google.com/apppasswords and create one named Opportunity Watcher.")
    print("3. Copy the 16 character password.")
    to = ask("Email address that should receive the alerts")
    if not to:
        print("Skipping email.")
        return
    user = ask("Sending Gmail address (the account that made the app password)", default=to)
    pw = ask("Paste the app password (nothing will show while you paste)", secret=True)
    if not pw:
        print("Skipping email.")
        return
    values.update({
        "EMAIL_TO": to, "SMTP_USER": user, "SMTP_PASSWORD": pw.replace(" ", ""),
        "EMAIL_FROM": user, "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "465",
    })
    if not user.lower().endswith("@gmail.com"):
        host = ask("SMTP host for your email provider", default="smtp.gmail.com")
        port = ask("SMTP port (465 for SSL, 587 for STARTTLS)", default="465")
        values["SMTP_HOST"], values["SMTP_PORT"] = host, port
    print("Email saved.")


def push_github_secret(env_path):
    """Store the whole .env file as ONE GitHub secret named ENV_FILE (the workflow reads it)."""
    if not shutil.which("gh"):
        return False
    if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode != 0:
        print("GitHub CLI is installed but not logged in. Run: gh auth login")
        return False
    r = subprocess.run(["gh", "secret", "set", "ENV_FILE"], input=env_path.read_text(encoding="utf-8"),
                       text=True, capture_output=True)
    if r.returncode != 0:
        print("Could not set the secret. Is this folder connected to your GitHub repo?")
        return False
    print("Added the secret ENV_FILE to your GitHub repo.")
    return True


def main():
    print("Opportunity Watcher setup\n")
    values = {}
    if ENV_FILE.exists() and not yes("A .env file already exists. Replace it?", default=False):
        print("Keeping the existing file. Run python bot.py --test-notify to test it.")
        return 0
    if yes("Set up Telegram alerts?"):
        setup_telegram(values)
    if yes("Set up email alerts?"):
        setup_email(values)
    if not values:
        print("Nothing was set up. Run the wizard again when you are ready.")
        return 1
    write_env(ENV_FILE, values)
    print(f"\nSaved to {ENV_FILE.name}.")

    for k, v in values.items():
        os.environ[k] = v
    print("\nSending a test message to each channel...")
    res = bot.notify("Opportunity Watcher test", "Opportunity Watcher test message. This channel is working.")
    if not any(v for v in res.values() if v is not None):
        print("No test message was delivered. Check the details and run the wizard again.")

    print("\n--- 24/7 on GitHub ---")
    print("The schedule runs on GitHub, so it needs your details there too, as ONE secret named ENV_FILE.")
    if yes("Copy them to your GitHub repo now? (needs the GitHub CLI 'gh')", default=False):
        if not push_github_secret(ENV_FILE):
            print("Add it by hand: repo, Settings, Secrets and variables, Actions, New repository secret.")
            print("Name: ENV_FILE    Secret: paste the whole content of the .env file")
    else:
        print("Add it by hand: repo, Settings, Secrets and variables, Actions, New repository secret.")
        print("Name: ENV_FILE    Secret: paste the whole content of the .env file")
    print("\nDone. Try:  python bot.py --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
