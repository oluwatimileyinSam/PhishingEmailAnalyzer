"""Tests for analyzer.py. They read the sample emails in samples/ and need
no API keys and no network. Run them with:

    python3 -m unittest discover -s tests -v
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from email.message import EmailMessage

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import analyzer  # noqa: E402

SAMPLES = os.path.join(ROOT, "samples")


def scan(name):
    msg = analyzer.load_email(os.path.join(SAMPLES, name))
    return analyzer.analyze_email(msg)


def reasons(result):
    return " ".join(reason for points, reason in result["findings"])


def scan_body(body, kind="html", charset="utf-8"):
    """Scan a small test email with the given body."""
    raw = (
        "From: sender@mail.example\nSubject: Hello\nMIME-Version: 1.0\n"
        "Content-Type: text/" + kind + "; charset=" + charset + "\n\n" + body + "\n"
    )
    return analyzer.analyze_email(analyzer.load_email_bytes(raw.encode("utf-8")))


class TestSafeEmail(unittest.TestCase):
    def setUp(self):
        self.result = scan("safe.eml")

    def test_no_warnings(self):
        self.assertEqual(self.result["score"], 0)
        self.assertEqual(self.result["level"], "NO WARNINGS")
        self.assertEqual(self.result["findings"], [])

    def test_no_mitre_tags(self):
        self.assertEqual(self.result["mitre"], [])

    def test_advice_still_says_verify(self):
        self.assertIn("does not mean the email is safe", self.result["advice"][0])


class TestBankChangeEmail(unittest.TestCase):
    def setUp(self):
        self.result = scan("bank_change.eml")
        self.text = reasons(self.result)

    def test_high_risk(self):
        self.assertEqual(self.result["score"], 100)
        self.assertEqual(self.result["level"], "HIGH")

    def test_auth_failures(self):
        self.assertIn("SPF failed", self.text)
        self.assertIn("DKIM missing", self.text)
        self.assertIn("DMARC failed", self.text)

    def test_reply_to_mismatch(self):
        self.assertIn("Reply To goes to a different domain (mailbox.example)", self.text)

    def test_lookalike_display_name(self):
        self.assertIn("Display name uses 'northwind'", self.text)

    def test_payment_and_no_verify_wording(self):
        self.assertIn("Payment or bank detail request", self.text)
        self.assertIn("Tells you not to verify by phone", self.text)

    def test_payment_advice(self):
        advice = " ".join(self.result["advice"])
        self.assertIn("Before any payment or bank detail change", advice)

    def test_iocs(self):
        iocs = self.result["iocs"]
        self.assertEqual(iocs["domains"], ["northwlndco.example", "mailbox.example"])
        self.assertEqual(iocs["urls"], [])
        self.assertEqual(iocs["hashes"], [])


class TestLinkPhishEmail(unittest.TestCase):
    def setUp(self):
        self.result = scan("link_phish.eml")
        self.text = reasons(self.result)

    def test_high_risk(self):
        self.assertEqual(self.result["level"], "HIGH")

    def test_hidden_link_and_raw_ip(self):
        self.assertIn("Link text shows northwindbank.example but the link goes to 198.51.100.23", self.text)
        self.assertIn("raw IP address (198.51.100.23)", self.text)

    def test_double_extension_attachment(self):
        self.assertIn("Double extension in attachment name (Statement_Nov.pdf.exe)", self.text)

    def test_password_wording(self):
        self.assertIn("Asks for a password or login", self.text)

    def test_mitre_tags(self):
        ids = [technique_id for technique_id, name in self.result["mitre"]]
        self.assertEqual(ids, ["T1566.001", "T1566.002"])

    def test_sender_ip_skips_internal_hops(self):
        self.assertEqual(self.result["iocs"]["sender_ip"], "203.0.113.45")

    def test_urls_and_hash(self):
        iocs = self.result["iocs"]
        self.assertIn("http://198.51.100.23/login", iocs["urls"])
        self.assertEqual(len(iocs["hashes"]), 1)
        filename, sha256 = iocs["hashes"][0]
        self.assertEqual(filename, "Statement_Nov.pdf.exe")
        self.assertEqual(len(sha256), 64)


class TestMacroAttachmentEmail(unittest.TestCase):
    def setUp(self):
        self.result = scan("macro_attachment.eml")

    def test_low_risk_macro(self):
        self.assertEqual(self.result["score"], 15)
        self.assertEqual(self.result["level"], "LOW")
        self.assertIn("Macro enabled Office file (Invoice_Nov.docm)", reasons(self.result))

    def test_attachment_tag_only(self):
        ids = [technique_id for technique_id, name in self.result["mitre"]]
        self.assertEqual(ids, ["T1566.001"])


class TestHelpers(unittest.TestCase):
    def test_get_level(self):
        self.assertEqual(analyzer.get_level(0), "NO WARNINGS")
        self.assertEqual(analyzer.get_level(29), "LOW")
        self.assertEqual(analyzer.get_level(30), "MEDIUM")
        self.assertEqual(analyzer.get_level(60), "HIGH")

    def test_get_host(self):
        self.assertEqual(analyzer.get_host("https://www.Example.com/login"), "example.com")
        self.assertEqual(analyzer.get_host("example.com/path"), "example.com")

    def test_get_extensions(self):
        self.assertEqual(analyzer.get_extensions("Invoice.pdf.exe"), [".pdf", ".exe"])
        self.assertEqual(analyzer.get_extensions("README"), [])

    def test_internal_ips(self):
        self.assertTrue(analyzer.is_internal_ip("10.1.2.3"))
        self.assertTrue(analyzer.is_internal_ip("192.168.0.5"))
        self.assertFalse(analyzer.is_internal_ip("203.0.113.45"))

    def test_url_shortener(self):
        msg = EmailMessage()
        msg["From"] = "a@example.com"
        msg["Subject"] = "hi"
        msg.set_content('<a href="https://bit.ly/abc">click</a>', subtype="html")
        findings = analyzer.check_links(msg)
        self.assertEqual(len(findings), 1)
        self.assertIn("URL shortener (bit.ly)", findings[0][1])

    def test_score_is_capped_at_100(self):
        result = scan("link_phish.eml")
        total = sum(points for points, reason in result["findings"])
        self.assertGreater(total, 100)
        self.assertEqual(result["score"], 100)


class TestBrokenEmails(unittest.TestCase):
    def test_unknown_charset_is_still_scanned(self):
        result = scan_body("<p>Verify your password</p>", charset="x-fake")
        self.assertIn("Asks for a password or login", reasons(result))

    def test_broken_link_does_not_stop_the_scan(self):
        result = scan_body('<a href="https://[bad">bank.example</a> Verify your password')
        self.assertIn("Asks for a password or login", reasons(result))
        self.assertIn("the link goes to an unreadable address", reasons(result))


class TestHiddenText(unittest.TestCase):
    def test_words_written_as_html_codes(self):
        result = scan_body("&#118;erify&nbsp;your&#x20;password")
        self.assertIn("verify your password", reasons(result))

    def test_invisible_characters_inside_a_word(self):
        result = scan_body("ver&#8203;ify your pass\u200bword")
        self.assertIn("verify your password", reasons(result))

    def test_curly_apostrophe(self):
        self.assertIn("don't call", reasons(scan_body("Please don\u2019t call me")))

    def test_url_is_the_one_the_browser_opens(self):
        result = scan_body('<a href="https://evil.example/?a=1&amp;b=2">open</a>')
        self.assertEqual(result["iocs"]["urls"], ["https://evil.example/?a=1&b=2"])

    def test_link_host_written_as_html_codes(self):
        result = scan_body('<a href="http&#58;//203.0.113.9/x">open</a>')
        self.assertIn("raw IP address (203.0.113.9)", reasons(result))

    def test_normal_link_parameters_are_kept(self):
        result = scan_body('<a href="https://shop.example/?a=1&copy=2">open</a>')
        self.assertEqual(result["iocs"]["urls"], ["https://shop.example/?a=1&copy=2"])


class TestTypedLinks(unittest.TestCase):
    def test_raw_ip_in_a_plain_text_email(self):
        result = scan_body("Log in at http://203.0.113.9/login now", kind="plain")
        self.assertIn("raw IP address (203.0.113.9)", reasons(result))
        self.assertEqual([tag[0] for tag in result["mitre"]], ["T1566.002"])

    def test_shortener_in_angle_brackets(self):
        result = scan_body("Open <https://bit.ly/abc>", kind="plain")
        self.assertIn("URL shortener (bit.ly)", reasons(result))

    def test_sentence_marks_are_not_part_of_the_url(self):
        result = scan_body("See https://evil.example/a. Or (https://evil.example/b), ok?", kind="plain")
        self.assertEqual(result["iocs"]["urls"], ["https://evil.example/a", "https://evil.example/b"])

    def test_brackets_inside_a_url_are_kept(self):
        self.assertEqual(analyzer.trim_url("https://wiki.example/A_(b)"), "https://wiki.example/A_(b)")

    def test_same_link_is_not_counted_twice(self):
        result = scan_body('<a href="http://203.0.113.9/x">http://203.0.113.9/x</a>')
        self.assertEqual(reasons(result).count("raw IP address"), 1)

    def test_normal_typed_link_adds_no_points(self):
        result = scan_body("See https://shop.example/help", kind="plain")
        self.assertNotIn("Link", reasons(result))


class TestReportedEmail(unittest.TestCase):
    def load(self, name):
        return analyzer.load_email(os.path.join(SAMPLES, name))

    def test_attack_inside_the_report_is_found(self):
        result = analyzer.analyze_reported_email(self.load("reported_phish.eml"))
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["iocs"]["sender_ip"], "203.0.113.45")
        self.assertIn("attached to: Is this email real?", analyzer.format_report(result))

    def test_eml_sent_as_a_normal_file(self):
        outer = self.load("safe.eml")
        with open(os.path.join(SAMPLES, "link_phish.eml"), "rb") as f:
            outer.add_attachment(f.read(), maintype="application", subtype="octet-stream", filename="mail.eml")
        self.assertEqual(analyzer.analyze_reported_email(outer)["score"], 100)

    def test_harmless_attachment_cannot_lower_the_score(self):
        outer = self.load("link_phish.eml")
        outer.add_attachment(self.load("safe.eml"))
        result = analyzer.analyze_reported_email(outer)
        self.assertEqual(result["score"], 100)
        self.assertIn("None scored higher", result["note"])

    def test_normal_email_has_no_note(self):
        self.assertNotIn("note", analyzer.analyze_reported_email(self.load("link_phish.eml")))


class TestReportOutput(unittest.TestCase):
    def test_format_report_sections(self):
        text = analyzer.format_report(scan("link_phish.eml"))
        self.assertIn("Risk score: 100 / 100 (HIGH)", text)
        self.assertIn("MITRE ATT&CK:", text)
        self.assertIn("===== IOCs (copy into ticket) =====", text)

    def test_main_with_report_flag_saves_file(self):
        path = os.path.join(SAMPLES, "safe.eml")
        old_cwd = os.getcwd()
        old_argv = sys.argv
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            sys.argv = ["analyzer.py", path, "--report"]
            output = io.StringIO()
            try:
                with redirect_stdout(output):
                    analyzer.main()
            finally:
                os.chdir(old_cwd)
                sys.argv = old_argv
            printed = output.getvalue()
            self.assertIn("Risk score: 0 / 100 (NO WARNINGS)", printed)
            self.assertIn("Report saved to reports", printed)
            saved = os.listdir(os.path.join(tmp, "reports"))
            self.assertEqual(len(saved), 1)
            self.assertTrue(saved[0].startswith("safe_"))


class TestDefang(unittest.TestCase):
    def test_url_domain_and_ip(self):
        self.assertEqual(analyzer.defang("https://evil.example/a.php"), "hxxps[://]evil[.]example/a[.]php")
        self.assertEqual(analyzer.defang("HTTP://evil.example"), "hxxp[://]evil[.]example")
        self.assertEqual(analyzer.defang("evil.example"), "evil[.]example")
        self.assertEqual(analyzer.defang("203.0.113.45"), "203[.]0[.]113[.]45")

    def test_url_inside_a_url(self):
        url = "https://a.example/?next=https://b.example"
        self.assertEqual(analyzer.defang(url), "hxxps[://]a[.]example/?next=https[://]b[.]example")

    def test_text_keeps_normal_words(self):
        self.assertEqual(analyzer.defang_text("Pay 1.50 now. See evil.example"), "Pay 1.50 now. See evil[.]example")

    def test_report_has_no_live_links(self):
        text = analyzer.format_report(scan("link_phish.eml"))
        self.assertIn("hxxp[://]198[.]51[.]100[.]23/login", text)
        self.assertIn("security@northwindbank[.]example", text)
        for live in ["http://", "https://", "198.51.100.23", "203.0.113.45", "northwindbank.example"]:
            self.assertNotIn(live, text)

    def test_attachment_names_stay_readable(self):
        text = analyzer.format_report(scan("link_phish.eml"))
        self.assertIn("attachment name (Statement_Nov.pdf.exe)", text)

    def test_scan_result_is_not_changed(self):
        result = scan("link_phish.eml")
        analyzer.format_report(result)
        self.assertIn("http://198.51.100.23/login", result["iocs"]["urls"])

    def test_raw_report_keeps_live_links(self):
        text = analyzer.format_report(scan("link_phish.eml"), raw=True)
        self.assertIn("http://198.51.100.23/login", text)
        self.assertIn("RAW, live links, do not paste", text)
        self.assertNotIn("[.]", text)

    def test_raw_flag_on_command_line(self):
        old_argv = sys.argv
        sys.argv = ["analyzer.py", "--raw", os.path.join(SAMPLES, "link_phish.eml")]
        output = io.StringIO()
        try:
            with redirect_stdout(output):
                analyzer.main()
        finally:
            sys.argv = old_argv
        self.assertIn("http://198.51.100.23/login", output.getvalue())


if __name__ == "__main__":
    unittest.main()
