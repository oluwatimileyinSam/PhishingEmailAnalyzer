import datetime
import os

os.environ["WATCHER_DB"] = "demo.db"

import store
from analyzer import defang_text

ALERTS = [
    (6, 9, "MEDIUM", "Risky email from billing@acme-payments.example: Invoice 4471", "+35 Copies an earlier email from billing@acme.example (2026-11-01) but comes from a different domain: billing@acme-payments.example"),
    (6, 14, "LOW", "New mailbox rule: Test newsletters", "+10 Marks matching mail as read, so you may not notice it"),
    (5, 10, "HIGH", "New mailbox rule: Forward invoices", "+50 Sends matching mail to another address: archive@example.org\n+20 Targets mail about money or security: invoice"),
    (4, 8, "MEDIUM", "Risky email from news@paper.example: Weekly update", "+30 Same wording as an earlier email from the same sender (2026-11-09), but the links point to new domains: tracker.example"),
    (3, 11, "HIGH", "Risky email from security@bank.example: Your account will be locked", "+20 Link goes to a raw IP address (198.51.100.23) instead of a domain name\n+25 Double extension in attachment name (Statement_Nov.pdf.exe): the real file type is hidden"),
    (3, 16, "MEDIUM", "Mailbox rule changed: Test newsletters", "+35 Moves matching mail to a folder people rarely check: Deleted Items"),
    (2, 9, "INFO", "Mailbox rule removed: Test delete", ""),
    (1, 7, "HIGH", "Risky email from finance@northwlndco.example: URGENT bank details", "+20 Display name uses 'northwind' but the sender domain is northwlndco.example\n+15 Payment or bank detail request: bank details, new account number"),
    (1, 12, "MEDIUM", "Risky email from sam@example.org: Invoice for your review", "Attachment Invoice_Nov.docm: 30 / 100 (MEDIUM). Macro enabled Office file (.docm): macros can run code"),
    (0, 6, "WARNING", "The mailbox watcher could not sign in, so it is not checking your mailbox.", ""),
    (0, 8, "HIGH", "New mailbox rule: Hide bank mail", "+40 Deletes matching mail, so you may never see it\n+20 Targets mail about money or security: bank"),
]


def clean(line):
    # Same rule as the real alerts: defang links, keep attachment names readable
    if "attachment" in line.lower():
        return line
    return defang_text(line)


def main():
    path = store.DB_FILE
    if os.path.exists(path):
        os.remove(path)
    conn = store.connect()

    now = datetime.datetime.now(datetime.timezone.utc)
    for days_back, hour, level, title, reasons in ALERTS:
        day = (now - datetime.timedelta(days=days_back)).strftime("%Y-%m-%d")
        created = day + " " + str(hour).zfill(2) + ":15:00"
        title = clean(title)
        lines = [level + ": " + title]
        if reasons:
            lines = lines + [clean(line) for line in reasons.split("\n")]
        lines.append("")
        lines.append("What to do:")
        lines.append("1. Open the mailbox rules and check that you created this rule yourself.")
        lines.append("2. Verify the request by a call or in person.")
        conn.execute(
            "INSERT INTO alert_history (created, level, title, text) VALUES (?, ?, ?, ?)",
            (created, level, title, "\n".join(lines)),
        )

    for number in range(3):
        store.save_rule(conn, "rule" + str(number), "Demo rule " + str(number), "x")
    for number in range(120):
        store.mark_seen(conn, "message" + str(number), "2026-11-01T00:00:00Z")
    for number in range(85):
        conn.execute(
            "INSERT INTO fingerprints (message_id, received, sender, sender_domain, subject_hash, hashes, domains) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("fp" + str(number), "2026-11-01T00:00:00Z", "a@example.org", "example.org", "0", "[]", "[]"),
        )

    ran = now - datetime.timedelta(minutes=3)
    store.set_meta(conn, "last_run", ran.strftime("%Y-%m-%d %H:%M:%S"))
    store.set_meta(conn, "last_summary", "rules=3 new_mail=2 alerts_sent=2 waiting=0")
    store.set_meta(conn, "last_problems", "")
    conn.commit()
    conn.close()
    print("Demo data written to", path)


if __name__ == "__main__":
    main()