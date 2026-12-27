import json
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import telegram_alerts  # noqa: E402

ALERT = {
    "level": "HIGH",
    "title": "Risky email from security@bank.example: Your account will be locked",
    "reasons": [
        (20, "Link goes to a raw IP address (198.51.100.23) instead of a domain name"),
        (25, "Double extension in attachment name (Statement.pdf.exe): the real file type is hidden"),
    ],
    "notes": ["Attachment Statement.pdf.exe: 60 / 100 (HIGH). Program file"],
    "advice": ["Do not reply, click any link or open any attachment."],
}


class TestFormatAlert(unittest.TestCase):
    def setUp(self):
        self.text = telegram_alerts.format_alert(ALERT)

    def test_sender_and_ip_are_defanged(self):
        self.assertIn("security@bank[.]example", self.text)
        self.assertIn("198[.]51[.]100[.]23", self.text)
        self.assertNotIn("bank.example", self.text)
        self.assertNotIn("198.51.100.23", self.text)

    def test_attachment_names_stay_readable(self):
        self.assertEqual(self.text.count("Statement.pdf.exe"), 2)

    def test_first_line_is_level_and_title(self):
        # store.add_pending splits the first line into level and title
        self.assertTrue(self.text.startswith("HIGH: Risky email from "))

    def test_forwarding_rule_target_is_defanged(self):
        alert = {
            "level": "HIGH",
            "title": "New mailbox rule: Forward invoices",
            "reasons": [(50, "Sends matching mail to another address: archive@evil.example")],
            "advice": [],
        }
        self.assertIn("archive@evil[.]example", telegram_alerts.format_alert(alert))


class TestSendTelegram(unittest.TestCase):
    def test_link_previews_are_off(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b'{"ok": true}'
        with mock.patch("telegram_alerts.read_settings", return_value=("token", "42")):
            with mock.patch("urllib.request.urlopen", return_value=reply) as urlopen:
                self.assertEqual(telegram_alerts.send_telegram("hello"), (True, ""))
        body = json.loads(urlopen.call_args[0][0].data)
        self.assertEqual(body["link_preview_options"], {"is_disabled": True})


if __name__ == "__main__":
    unittest.main()
