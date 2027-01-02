import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# app.py will not start without these. Test values only.
os.environ["SECRET_KEY"] = "test-key"
os.environ["APP_PASSWORD"] = "test-password"

from app import app  # noqa: E402


class TestEmailPage(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def log_in(self):
        with self.client.session_transaction() as session:
            session["logged_in"] = True

    def scan(self, name):
        with open(os.path.join(ROOT, "samples", name), "rb") as f:
            response = self.client.post("/email", data={"email_file": (f, name)})
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_login_is_required(self):
        response = self.client.get("/email")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_page_has_no_live_links(self):
        self.log_in()
        page = self.scan("link_phish.eml")
        self.assertNotIn("198.51.100.23", page)
        self.assertNotIn("northwind-secure.example", page)
        self.assertIn("hxxp[://]198[.]51[.]100[.]23/login", page)

    def test_page_shows_iocs_and_mitre(self):
        self.log_in()
        page = self.scan("link_phish.eml")
        self.assertIn("Sender IP: 203[.]0[.]113[.]45", page)
        self.assertIn("T1566.002", page)
        self.assertIn("Statement_Nov.pdf.exe", page)

    def test_reported_email_shows_the_attack_inside(self):
        self.log_in()
        page = self.scan("reported_phish.eml")
        self.assertIn("attached to: Is this email real?", page)
        self.assertIn("100 / 100", page)

    def test_safe_email_still_works(self):
        self.log_in()
        self.assertIn("NO WARNINGS", self.scan("safe.eml"))


if __name__ == "__main__":
    unittest.main()
