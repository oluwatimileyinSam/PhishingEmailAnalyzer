# What it checks

Every check adds points. The total is capped at 100 and turned into a level:

| Score | Level |
| --- | --- |
| 60 to 100 | HIGH |
| 30 to 59 | MEDIUM |
| 1 to 29 | LOW |
| 0 | NO WARNINGS |

The tool only warns and advises. A low score does not mean an email or file is safe.

## Email analyzer (analyzer.py)

### Sender verification (Authentication-Results header)

| Check | Points |
| --- | --- |
| No Authentication-Results header | 10 |
| SPF fail | 15 |
| SPF softfail | 8 |
| DKIM fail | 15 |
| DKIM none (not signed) | 5 |
| DMARC fail | 20 |

### Sender

| Check | Points |
| --- | --- |
| Reply-To goes to a different domain than From | 15 |
| Display name uses a protected brand but the domain does not (lookalike) | 20 |

Protected brands are set in `BRANDS` at the top of analyzer.py.

### Links

| Check | Points |
| --- | --- |
| Link text shows one domain but the link goes to another | 20 |
| Link goes to a raw IP address | 20 |
| Link uses a URL shortener (bit.ly, tinyurl.com and others) | 10 |

The raw IP and shortener checks also read links typed as normal text, because mail apps make those clickable too.

### Wording

| Check | Points |
| --- | --- |
| Urgency or pressure ("urgent", "within 24 hours", "will be locked") | 8 |
| Payment or bank detail change ("changed our bank", "wire transfer", "gift card") | 15 |
| Password or login request ("verify your password", "confirm your identity") | 12 |
| Tells you not to verify by phone ("do not call", "phone line is down") | 10 |

HTML codes (`&#117;rgent`), invisible characters inside a word and curly apostrophes are turned into normal text first, so they cannot hide a phrase.

### Attachments

| Check | Points |
| --- | --- |
| Double extension that hides the real type (invoice.pdf.exe) | 25 |
| Program or script (.exe, .js, .vbs, .ps1, .hta, .lnk and others) | 20 |
| Macro enabled Office file (.docm, .xlsm, .pptm) | 15 |
| Archive (.zip, .rar, .7z, .iso, .img) | 5 |

### Reported emails (an email attached to an email)

The command line and the web page scan the outer email and every email attached to it. The highest score is shown, with a note that says which one it is. Only one level is opened: an email inside an attached email is not scanned. The mailbox watcher does not open attached emails.

### Broken emails

A fake charset name or a broken link does not stop the scan. The text is read as well as possible and every check still runs.

### MITRE ATT&CK tags

| Technique | When |
| --- | --- |
| T1566.001 Phishing: Spearphishing Attachment | An attachment check fires and the email has an attachment |
| T1566.002 Phishing: Spearphishing Link | A link or password check fires and the email has a URL |

An email with no link and no attachment, like a fake bank detail change, gets no tag. That is business email compromise, which works through wording alone.

### IOCs

Every scan ends with a block for a ticket: sender IP (first outside IP in the Received headers, read from the bottom), domains (From, Reply-To, Return-Path and links), URLs, and a SHA256 for each attachment. URLs, domains and IPs are defanged in the report. Attachment names are left as they are. Add `--raw` for live values and `--report` to save everything to `reports/`.

### Example

    python3 analyzer.py samples/bank_change.eml

    Risk score: 100 / 100 (HIGH)

    Reasons:
      +15 SPF failed: the sending server is not allowed to send for this domain
      +5 DKIM missing: the email is not signed
      +20 DMARC failed: the email does not match the domain's own rules
      +15 Reply To goes to a different domain (mailbox[.]example) than the sender (northwlndco[.]example)
      +20 Display name uses 'northwind' but the sender domain is northwlndco[.]example
      +8 Urgency or pressure wording: urgent, immediately, avoid penalties
      +15 Payment or bank detail request: bank details, changed our bank, new account number, outstanding invoice
      +10 Tells you not to verify by phone: do not call, phone line is down

## File scanner (file_scanner.py)

The scanner reads the first bytes of the file to find its real type, then checks the name against it.

### Name and real type

| Check | Points |
| --- | --- |
| File is really a program but the name does not say so | 35 |
| File is really an archive but the name says something else | 30 |
| Real type does not match the extension | 15 |
| Double extension that hides the real type | 25 |
| Program or script extension | 20 |
| Macro enabled Office extension | 15 |
| Archive extension | 5 |

### PDF

| Check | Points |
| --- | --- |
| Can launch a program (/Launch) | 35 |
| Contains JavaScript (/JavaScript, /JS) | 30 |
| Carries an embedded file (/EmbeddedFile) | 15 |
| Runs an action on open (/OpenAction, /AA) | 10 |

### Scripts (.js, .bat, .cmd, .ps1, .vbs, .hta and others)

| Check | Points |
| --- | --- |
| Downloads from the internet (DownloadString, certutil, curl) | 20 |
| Encoded commands (-EncodedCommand, FromBase64String) | 20 |
| Bypasses security or hides its window (-ExecutionPolicy Bypass, -w hidden) | 20 |
| Builds or hides code while running (eval, IEX) | 15 |
| Starts other programs (WScript.Shell, powershell, cmd.exe) | 15 |
| Silent install switches (/quiet, /qn) | 15 |
| Very long block of encoded text | 15 |

### Office files and archives

| Check | Points |
| --- | --- |
| Office file contains a macro project | 30 |
| Name says no macros (.docx) but the file has one | 20 |
| Archive contains programs or scripts | 30 |
| Archive contains a double extension file | 25 |
| Archive may be a zip bomb | 25 |
| Archive is password protected (contents cannot be checked) | 20 |
| Archive contains macro enabled Office files | 15 |

### Other

| Check | Points |
| --- | --- |
| EICAR antivirus test string | 60 |
| VirusTotal: 5 or more vendors say malicious (with --vt) | 60 |
| VirusTotal: 1 to 4 vendors say malicious | 30 |
| VirusTotal: any vendor says suspicious | 10 |

The VirusTotal lookup sends only the SHA256 hash, never the file. It needs `VT_API_KEY` in your .env file.

    python3 make_test_files.py
    python3 file_scanner.py file_samples/report.pdf
    python3 file_scanner.py file_samples/report.pdf --vt