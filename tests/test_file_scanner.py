"""Tests for file_scanner.py. Test files are built in memory, so nothing
harmful is saved to disk. VirusTotal is mocked, so no API key and no
network are needed.
"""
import io
import json
import os
import sys
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import file_scanner  # noqa: E402

EICAR = (
    b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$"
    b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
)


def reasons(result):
    return " ".join(reason for points, reason in result["findings"])


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body):
        self.body = json.dumps(body).encode("utf-8")

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def vt_answer(malicious=0, suspicious=0, undetected=60, harmless=0):
    stats = {
        "malicious": malicious,
        "suspicious": suspicious,
        "undetected": undetected,
        "harmless": harmless,
    }
    return FakeResponse({"data": {"attributes": {"last_analysis_stats": stats}}})


def http_error(code):
    return urllib.error.HTTPError(file_scanner.VT_URL, code, "error", None, None)


class TestFileTypes(unittest.TestCase):
    def test_detect_type(self):
        self.assertEqual(file_scanner.detect_type(b""), "empty")
        self.assertEqual(file_scanner.detect_type(b"MZ\x90\x00"), "exe")
        self.assertEqual(file_scanner.detect_type(b"%PDF-1.7"), "pdf")
        self.assertEqual(file_scanner.detect_type(b"hello world"), "text")

    def test_plain_text_file_is_clean(self):
        result = file_scanner.scan_file("notes.txt", b"Meeting at 10.\n")
        self.assertEqual(result["score"], 0)
        self.assertEqual(result["level"], "NO WARNINGS")
        self.assertEqual(result["type"], "plain text")

    def test_program_disguised_as_pdf(self):
        result = file_scanner.scan_file("invoice.pdf", b"MZ" + b"\x00" * 100)
        self.assertIn("really a Windows program, but its name does not say so", reasons(result))

    def test_double_extension(self):
        result = file_scanner.scan_file("Statement.pdf.exe", b"MZ" + b"\x00" * 100)
        self.assertIn("Double extension in the file name", reasons(result))
        self.assertEqual(result["level"], "MEDIUM")


class TestContentChecks(unittest.TestCase):
    def test_pdf_with_javascript(self):
        data = b"%PDF-1.7\n1 0 obj << /OpenAction 2 0 R /JS (app.alert(1)) >>"
        text = reasons(file_scanner.scan_file("report.pdf", data))
        self.assertIn("PDF contains JavaScript", text)
        self.assertIn("automatic open action", text)

    def test_pdf_hidden_name_is_decoded(self):
        data = b"%PDF-1.7\n<< /J#61vaScript (x) >>"
        self.assertIn("PDF contains JavaScript", reasons(file_scanner.scan_file("a.pdf", data)))

    def test_powershell_download_script(self):
        data = b"powershell -nop -w hidden -enc AAAA; Invoke-WebRequest http://x"
        text = reasons(file_scanner.scan_file("update.ps1", data))
        self.assertIn("can download files from the internet", text)
        self.assertIn("uses encoded commands", text)

    def test_zip_with_program_inside(self):
        data = make_zip({"invoice.pdf.exe": b"MZ"})
        text = reasons(file_scanner.scan_file("invoice.zip", data))
        self.assertIn("Archive contains programs or scripts: invoice.pdf.exe", text)
        self.assertIn("Archive contains a file with a double extension", text)

    def test_docx_with_macro_project(self):
        data = make_zip({"[Content_Types].xml": "<Types/>", "word/vbaProject.bin": b"x"})
        text = reasons(file_scanner.scan_file("report.docx", data))
        self.assertIn("Office file contains a macro project", text)
        self.assertIn("The file name says no macros", text)

    def test_damaged_zip(self):
        text = reasons(file_scanner.scan_file("files.zip", b"PK\x03\x04broken"))
        self.assertIn("could not be read", text)

    def test_eicar_test_string(self):
        result = file_scanner.scan_file("eicar.txt", EICAR)
        self.assertIn("EICAR test string", reasons(result))
        self.assertEqual(result["level"], "HIGH")


class TestVirusTotal(unittest.TestCase):
    """VirusTotal is never called for real. urlopen is replaced by a fake."""

    def test_no_key_skips_lookup(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": ""}):
            with mock.patch("file_scanner.urllib.request.urlopen") as urlopen:
                findings, notes = file_scanner.check_virustotal("a" * 64)
        urlopen.assert_not_called()
        self.assertEqual(findings, [])
        self.assertIn("no VT_API_KEY", notes[0])

    def test_many_vendors_flag_file(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", return_value=vt_answer(malicious=12)):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertEqual(findings[0][0], 60)
        self.assertIn("12 of 72 security vendors", findings[0][1])

    def test_few_vendors_flag_file(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", return_value=vt_answer(malicious=2)):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertEqual(findings[0][0], 30)

    def test_clean_file(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", return_value=vt_answer()):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertEqual(findings, [])
        self.assertIn("none of 60 security vendors", notes[0])

    def test_unknown_hash(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", side_effect=http_error(404)):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertIn("never seen this file hash", notes[0])

    def test_rate_limit(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", side_effect=http_error(429)):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertIn("limit reached", notes[0])

    def test_network_down(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", side_effect=OSError("no network")):
                findings, notes = file_scanner.check_virustotal("a" * 64)
        self.assertIn("could not be reached", notes[0])

    def test_scan_file_adds_vt_finding(self):
        with mock.patch.dict(os.environ, {"VT_API_KEY": "test"}):
            with mock.patch("file_scanner.urllib.request.urlopen", return_value=vt_answer(malicious=8)):
                result = file_scanner.scan_file("notes.txt", b"hello", use_virustotal=True)
        self.assertIn("VirusTotal: 8 of 68", reasons(result))
        self.assertIn("Security vendors flagged this file. Do not open it.", result["advice"])


if __name__ == "__main__":
    unittest.main()
