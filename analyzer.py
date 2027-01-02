import hashlib
import ipaddress
import os
import re
import sys
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from html import unescape
from urllib.parse import urlparse

BRANDS = ["northwind"]
SHORTENERS = ["bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly"]

URGENCY_WORDS = [
    "urgent", "immediately", "right away", "act now", "final notice",
    "in 24 hours", "within 24 hours", "will be locked", "will be suspended",
    "avoid penalties",
]
PAYMENT_WORDS = [
    "bank details", "changed our bank", "change our bank", "new account number",
    "new bank account", "outstanding invoice", "wire transfer", "gift card",
]
PASSWORD_WORDS = [
    "verify your password", "confirm your password", "enter your password",
    "verify your account", "confirm your identity", "login details",
]
NO_VERIFY_WORDS = [
    "do not call", "don't call", "do not contact", "phone line is down",
]

RISKY_EXTENSIONS = [".exe", ".msi", ".js", ".vbs", ".scr", ".bat", ".cmd", ".ps1", ".jar", ".hta", ".lnk", ".com"]
MACRO_EXTENSIONS = [".docm", ".xlsm", ".pptm"]
ARCHIVE_EXTENSIONS = [".zip", ".rar", ".7z", ".iso", ".img"]
DOCUMENT_EXTENSIONS = [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".jpg", ".png"]


def load_email(path):
    with open(path, "rb") as f:
        return BytesParser(policy=policy.default).parse(f)

def load_email_bytes(data):
    return BytesParser(policy=policy.default).parsebytes(data)


def get_result(auth_text, name):
    match = re.search(name + r"=(\w+)", auth_text)
    if match:
        return match.group(1)
    return None


def get_domain(address):
    if "@" not in address:
        return ""
    return address.rsplit("@", 1)[1].lower()


def get_host(url):
    url = url.strip()
    if "://" not in url:
        url = "http://" + url
    try:
        host = urlparse(url).hostname
    except ValueError:
        # A broken link like https://[bad makes urlparse stop with an error
        return ""
    if host is None:
        return ""
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def get_html(msg):
    body = msg.get_body(preferencelist=("html", "plain"))
    if body is None:
        return ""
    try:
        return body.get_content()
    except (LookupError, ValueError):
        # The sender picks the charset name, so it can be one that does not
        # exist. Read the text anyway instead of stopping the whole scan.
        data = body.get_payload(decode=True) or b""
        return data.decode("utf-8", errors="replace")


def decode_entities(text):
    # HTML can write any letter as a code: &#117; is "u" and &amp; is "&".
    # Only codes that end with ; are decoded, so ?a=1&copy=2 in a link is safe.
    return re.sub(r"&(?:#\d+|#x[0-9a-f]+|\w+);", lambda match: unescape(match.group(0)), text, flags=re.I)


# Characters with no width. They split a word without the reader seeing it.
INVISIBLE = re.compile("[\u00ad\u200b\u200c\u200d\u2060\ufeff]")


def get_text(msg):
    subject = str(msg["Subject"] or "")
    body = re.sub(r"<[^>]+>", " ", get_html(msg))
    text = subject + " " + decode_entities(body)
    text = INVISIBLE.sub("", text).replace("\u2019", "'")
    return " ".join(text.lower().split())


def find_words(text, words):
    found = []
    for word in words:
        if word in text:
            found.append(word)
    return found


def get_extensions(filename):
    parts = filename.lower().split(".")
    extensions = []
    for part in parts[1:]:
        extensions.append("." + part)
    return extensions


def check_authentication(msg):
    findings = []
    auth = msg["Authentication-Results"]

    if auth is None:
        findings.append((10, "No sender verification results found in the headers"))
        return findings

    auth = str(auth).lower()
    spf = get_result(auth, "spf")
    dkim = get_result(auth, "dkim")
    dmarc = get_result(auth, "dmarc")

    if spf == "fail":
        findings.append((15, "SPF failed: the sending server is not allowed to send for this domain"))
    elif spf == "softfail":
        findings.append((8, "SPF soft failed: the sending server is probably not allowed"))

    if dkim == "fail":
        findings.append((15, "DKIM failed: the email signature is invalid"))
    elif dkim == "none":
        findings.append((5, "DKIM missing: the email is not signed"))

    if dmarc == "fail":
        findings.append((20, "DMARC failed: the email does not match the domain's own rules"))

    return findings


def check_sender(msg):
    findings = []

    from_name, from_addr = parseaddr(str(msg["From"]))
    from_domain = get_domain(from_addr)

    reply_to = msg["Reply-To"]
    if reply_to is not None:
        reply_name, reply_addr = parseaddr(str(reply_to))
        reply_domain = get_domain(reply_addr)
        if reply_domain != from_domain:
            findings.append((15, "Reply To goes to a different domain (" + reply_domain + ") than the sender (" + from_domain + ")"))

    for brand in BRANDS:
        if brand in from_name.lower() and brand not in from_domain:
            findings.append((20, "Display name uses '" + brand + "' but the sender domain is " + from_domain))

    return findings


def trim_url(url):
    # In a sentence the full stop or bracket after a link is not part of it
    while url:
        if url[-1] in ".,;:!?*'":
            url = url[:-1]
        elif url[-1] == ")" and url.count(")") > url.count("("):
            url = url[:-1]
        elif url[-1] == "]" and url.count("]") > url.count("["):
            url = url[:-1]
        else:
            break
    return url


def find_typed_urls(html):
    # Links typed as normal text. Mail apps make these clickable too.
    found = re.findall(r"""https?://[^\s"'<>]+""", decode_entities(html), re.I)
    return [trim_url(url) for url in found]


def check_host(host):
    findings = []
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
        findings.append((20, "Link goes to a raw IP address (" + host + ") instead of a domain name"))

    if host in SHORTENERS:
        findings.append((10, "Link uses a URL shortener (" + host + ") that hides the real destination"))
    return findings


def check_links(msg):
    findings = []
    html = get_html(msg)
    checked = []
    links = re.findall(r"""<a\s[^>]*href=["']([^"']+)["'][^>]*>(.*?)</a>""", html, re.I | re.S)

    for href, text in links:
        href = decode_entities(href)
        text = decode_entities(re.sub(r"<[^>]+>", "", text)).strip()
        real_host = get_host(href)

        shown_host = ""
        if "." in text and " " not in text:
            shown_host = get_host(text)

        if shown_host and shown_host != real_host:
            findings.append((20, "Link text shows " + shown_host + " but the link goes to " + (real_host or "an unreadable address")))

        findings = findings + check_host(real_host)
        checked.append(real_host)

    # Remove the HTML tags, but keep a link written as <https://...>
    visible = re.sub(r"<(?!https?://)[^>]+>", " ", html, flags=re.I)
    for url in find_typed_urls(visible):
        host = get_host(url)
        if host not in checked:
            findings = findings + check_host(host)
            checked.append(host)

    return findings


def check_wording(msg):
    findings = []
    text = get_text(msg)

    found = find_words(text, URGENCY_WORDS)
    if found:
        findings.append((8, "Urgency or pressure wording: " + ", ".join(found)))

    found = find_words(text, PAYMENT_WORDS)
    if found:
        findings.append((15, "Payment or bank detail request: " + ", ".join(found)))

    found = find_words(text, PASSWORD_WORDS)
    if found:
        findings.append((12, "Asks for a password or login: " + ", ".join(found)))

    found = find_words(text, NO_VERIFY_WORDS)
    if found:
        findings.append((10, "Tells you not to verify by phone: " + ", ".join(found)))

    return findings


def check_attachments(msg):
    findings = []

    for part in msg.iter_attachments():
        filename = part.get_filename()
        if not filename:
            continue

        extensions = get_extensions(filename)
        if not extensions:
            continue

        last = extensions[-1]
        hiding_types = RISKY_EXTENSIONS + MACRO_EXTENSIONS + ARCHIVE_EXTENSIONS

        if len(extensions) >= 2 and extensions[-2] in DOCUMENT_EXTENSIONS and last in hiding_types:
            findings.append((25, "Double extension in attachment name (" + filename + "): the real file type is hidden"))

        if last in RISKY_EXTENSIONS:
            findings.append((20, "Risky attachment type (" + filename + "): programs and scripts can run code"))
        elif last in MACRO_EXTENSIONS:
            findings.append((15, "Macro enabled Office file (" + filename + "): macros can run code"))
        elif last in ARCHIVE_EXTENSIONS:
            findings.append((5, "Archive attachment (" + filename + "): archives can hide other files"))

    return findings


INTERNAL_NETWORKS = [
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
]


def is_internal_ip(text):
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return True
    for network in INTERNAL_NETWORKS:
        if ip in network:
            return True
    return False


def find_sender_ip(msg):
    # Received headers are added on top by each server, so the last one
    # is the first hop. The first outside IP from the bottom is the sender.
    received = msg.get_all("Received") or []
    for header in reversed(received):
        ips = re.findall(r"\[?(\d{1,3}(?:\.\d{1,3}){3})\]?", str(header))
        for ip in ips:
            if not is_internal_ip(ip):
                return ip
    return None


def find_urls(msg):
    urls = []
    html = get_html(msg)
    found = re.findall(r"""href=["']([^"']+)["']""", html, re.I)
    found = [decode_entities(url) for url in found]
    found = found + find_typed_urls(html)
    for url in found:
        url = url.strip()
        if url.lower().startswith("mailto:"):
            continue
        if url not in urls:
            urls.append(url)
    return urls


def find_domains(msg, urls):
    domains = []
    for name in ["From", "Reply-To", "Return-Path"]:
        value = msg[name]
        if value is None:
            continue
        address = parseaddr(str(value))[1]
        domain = get_domain(address)
        if domain and domain not in domains:
            domains.append(domain)

    for url in urls:
        host = get_host(url)
        if not host:
            continue
        if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
            continue
        if host not in domains:
            domains.append(host)
    return domains


def find_hashes(msg):
    hashes = []
    for part in msg.iter_attachments():
        data = part.get_payload(decode=True)
        if data is None:
            continue
        filename = part.get_filename() or "no name"
        sha256 = hashlib.sha256(data).hexdigest()
        hashes.append((filename, sha256))
    return hashes


def extract_iocs(msg):
    urls = find_urls(msg)
    return {
        "sender_ip": find_sender_ip(msg),
        "domains": find_domains(msg, urls),
        "urls": urls,
        "hashes": find_hashes(msg),
    }


def defang(text):
    # Break a URL, domain or IP so nobody can click it by mistake.
    # https://evil.com becomes hxxps[://]evil[.]com
    text = re.sub(r"^http", "hxxp", text, flags=re.I)
    text = text.replace("://", "[://]")
    return text.replace(".", "[.]")


# Finds URLs, IP addresses and domains inside a normal sentence
DEFANG_PATTERN = re.compile(
    r"""https?://[^\s"'<>]+"""
    r"|\d{1,3}(?:\.\d{1,3}){3}"
    r"|[\w-]+(?:\.[\w-]+)*\.(?:xn--[\w-]+|[^\W\d_]{2,})",
    re.I,
)

# These reasons name a file, not a link, so invoice.pdf.exe stays readable
ATTACHMENT_REASONS = (
    "Double extension", "Risky attachment", "Macro enabled", "Archive attachment",
)


def defang_text(text):
    return DEFANG_PATTERN.sub(lambda match: defang(match.group(0)), text)


def defang_reason(reason):
    if reason.startswith(ATTACHMENT_REASONS):
        return reason
    return defang_text(reason)


def keep_raw(text):
    return text


def format_iocs(iocs, raw=False):
    clean = keep_raw if raw else defang
    lines = []
    if raw:
        lines.append("===== IOCs (RAW, live links, do not paste) =====")
    else:
        lines.append("===== IOCs (copy into ticket) =====")
    lines.append("Sender IP: " + clean(iocs["sender_ip"] or "not found"))
    lines.append("Domains:")
    if iocs["domains"]:
        for domain in iocs["domains"]:
            lines.append("  " + clean(domain))
    else:
        lines.append("  none")
    lines.append("URLs:")
    if iocs["urls"]:
        for url in iocs["urls"]:
            lines.append("  " + clean(url))
    else:
        lines.append("  none")
    lines.append("Attachment SHA256:")
    if iocs["hashes"]:
        for filename, sha256 in iocs["hashes"]:
            lines.append("  " + sha256 + "  " + filename)
    else:
        lines.append("  none")
    lines.append("===================================")
    return lines


MITRE_ATTACHMENT = ("T1566.001", "Phishing: Spearphishing Attachment")
MITRE_LINK = ("T1566.002", "Phishing: Spearphishing Link")


def map_mitre(findings, iocs):
    tags = []
    reasons = ""
    for points, reason in findings:
        reasons = reasons + " " + reason.lower()

    if not findings:
        return tags

    attachment_words = ["attachment", "macro", "double extension"]
    for word in attachment_words:
        if word in reasons and iocs["hashes"]:
            tags.append(MITRE_ATTACHMENT)
            break

    link_words = ["link ", "raw ip", "url shortener", "password or login"]
    for word in link_words:
        if word in reasons and iocs["urls"]:
            tags.append(MITRE_LINK)
            break

    return tags


def format_mitre(tags):
    lines = []
    lines.append("MITRE ATT&CK:")
    if tags:
        for technique_id, name in tags:
            lines.append("  " + technique_id + "  " + name)
    else:
        lines.append("  none")
    return lines


def get_level(score):
    if score >= 60:
        return "HIGH"
    if score >= 30:
        return "MEDIUM"
    if score > 0:
        return "LOW"
    return "NO WARNINGS"


def build_advice(level, findings):
    reasons = ""
    for points, reason in findings:
        reasons = reasons + " " + reason.lower()

    advice = []

    if level == "HIGH":
        advice.append("Do not reply, click any link or open any attachment.")
    elif level == "MEDIUM":
        advice.append("Be careful. Check the sender before you act on this email.")
    else:
        advice.append("Minor warnings found. Read the reasons above before you act.")

    advice.append("Verify the sender and the content through a call or in person.")
    advice.append("Use a phone number you already have. Never use one from this email.")

    if "payment or bank" in reasons:
        advice.append("Before any payment or bank detail change, confirm it by a call or in person.")

    if "link " in reasons:
        advice.append("Do not click the links. Type the company address yourself or use a saved bookmark.")

    if "attachment" in reasons or "macro" in reasons:
        advice.append("Do not open the attachment. Ask the sender to confirm it by a call or in person.")

    if "password" in reasons:
        advice.append("Never enter a password from an email link. Go to the official site yourself.")

    if "spf" in reasons or "dkim" in reasons or "dmarc" in reasons:
        advice.append("The mail system could not confirm the sender. Treat the sender as unconfirmed.")

    return advice


def analyze_email(msg):
    findings = []
    findings = findings + check_authentication(msg)
    findings = findings + check_sender(msg)
    findings = findings + check_links(msg)
    findings = findings + check_wording(msg)
    findings = findings + check_attachments(msg)

    score = 0
    for points, reason in findings:
        score = score + points
    score = min(score, 100)

    level = get_level(score)

    if findings:
        advice = build_advice(level, findings)
    else:
        advice = [
            "No warnings found. This does not mean the email is safe.",
            "Still verify anything about money or passwords by a call or in person.",
        ]

    iocs = extract_iocs(msg)

    return {
        "from": str(msg["From"]),
        "subject": str(msg["Subject"]),
        "score": score,
        "level": level,
        "findings": findings,
        "advice": advice,
        "iocs": iocs,
        "mitre": map_mitre(findings, iocs),
    }


def find_attached_emails(msg):
    emails = []
    for part in msg.iter_attachments():
        name = (part.get_filename() or "").lower()
        if part.get_content_type() == "message/rfc822":
            emails.append(part.get_content())
        elif name.endswith(".eml"):
            emails.append(load_email_bytes(part.get_payload(decode=True) or b""))
    return emails


def analyze_reported_email(msg):
    # Staff report phishing by forwarding it as an attachment, so the attack is
    # inside the attached email. Everything is scanned and the highest score
    # wins. An attacker cannot get a low score by attaching a harmless email.
    outer = analyze_email(msg)
    best = outer
    attached = [analyze_email(item) for item in find_attached_emails(msg)]
    for result in attached:
        if result["score"] > best["score"]:
            best = result

    if best is not outer:
        best["note"] = "This result is for an email attached to: " + outer["subject"]
    elif attached:
        best["note"] = "Attached emails were scanned too. None scored higher than this one."
    return best


def format_report(result, raw=False):
    clean = keep_raw if raw else defang_text
    clean_reason = keep_raw if raw else defang_reason
    lines = []
    if "note" in result:
        lines.append("Note: " + clean(result["note"]))
    lines.append("From: " + clean(result["from"]))
    lines.append("Subject: " + clean(result["subject"]))
    lines.append("")
    lines.append("Risk score: " + str(result["score"]) + " / 100 (" + result["level"] + ")")
    lines.append("")

    if result["findings"]:
        lines.append("Reasons:")
        for points, reason in result["findings"]:
            lines.append("  +" + str(points) + " " + clean_reason(reason))
        lines.append("")
        lines.append("What to do:")
        number = 1
        for line in result["advice"]:
            lines.append("  " + str(number) + ". " + line)
            number = number + 1
    else:
        for line in result["advice"]:
            lines.append(line)

    lines.append("")
    lines = lines + format_mitre(result["mitre"])
    lines.append("")
    lines = lines + format_iocs(result["iocs"], raw)
    return "\n".join(lines)


def save_report(email_path, text):
    os.makedirs("reports", exist_ok=True)
    name = os.path.splitext(os.path.basename(email_path))[0]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = os.path.join("reports", name + "_" + stamp + ".txt")

    header = "Email Threat Analyzer report\n"
    header = header + "File: " + email_path + "\n"
    header = header + "Scanned: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S") + "\n\n"

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(header + text + "\n")
    return report_path


def main():
    args = sys.argv[1:]
    want_report = "--report" in args
    want_raw = "--raw" in args
    paths = [arg for arg in args if arg not in ("--report", "--raw")]

    if not paths:
        print("Usage: python3 analyzer.py samples/safe.eml [--report] [--raw]")
        return

    email_path = paths[0]
    msg = load_email(email_path)
    result = analyze_reported_email(msg)

    text = format_report(result, want_raw)
    print(text)

    if want_report:
        report_path = save_report(email_path, text)
        print()
        print("Report saved to " + report_path)


if __name__ == "__main__":
    main()
