import base64

import pytest

from docintake import intake_bytes, make_pdf, parse_eml
from docintake.extract import extract_amount, find_dates

INVOICE = b"""From: billing@acme.example
To: accounts@example.com
Subject: Invoice INV-2026-1042
Date: Mon, 02 Mar 2026 09:00:00 +0000
Content-Type: text/plain; charset=utf-8

Invoice number: INV-2026-1042
Invoice date: 2 March 2026
Due date: 1 April 2026
Subtotal: $1,000.00
Tax: $80.00
Total due: $1,080.00
Payment terms: Net 30.

Best regards,
Acme billing
Credit limit: $5,000.00
"""


def test_invoice_fields_and_signature_amount_ignored():
    r = intake_bytes(INVOICE, "inv.eml")
    assert r["doc_type"] == "invoice" and r["routing"] == "auto_accept"
    f = r["fields"]
    assert f["amount"]["value"] == 1080.0
    assert f["currency"]["value"] == "USD"
    assert f["date"]["value"] == "2026-03-02"
    assert f["due_date"]["value"] == "2026-04-01"
    assert f["invoice_number"]["value"] == "INV-2026-1042"
    assert f["subtotal"]["value"] == 1000.0 and f["tax"]["value"] == 80.0
    assert f["amount"]["snippet"].startswith("Total due")


def test_multipart_base64_body():
    body = base64.b64encode(
        b"Your package has shipped.\nTracking number: TRK123456\n"
        b"Shipped: 2026-03-05\n").decode()
    eml = (f"From: ship@shop.example\nSubject: Shipped\n"
           f"MIME-Version: 1.0\nContent-Type: multipart/alternative; "
           f"boundary=BB\n\n--BB\nContent-Type: text/plain\n"
           f"Content-Transfer-Encoding: base64\n\n{body}\n--BB--\n").encode()
    r = intake_bytes(eml, "ship.eml")
    assert r["doc_type"] == "shipping_notice"
    assert r["fields"]["tracking_number"]["value"] == "TRK123456"


def test_html_only_email():
    eml = (b"From: a@example.com\nSubject: Meeting invite\n"
           b"Content-Type: text/html\n\n<html><body><p>You are invited to "
           b"a meeting.</p><p>When: 9 March 2026</p><p>Agenda: plans. "
           b"Please RSVP.</p></body></html>")
    r = intake_bytes(eml, "meet.eml")
    assert r["doc_type"] == "meeting_invite"
    assert r["fields"]["date"]["value"] == "2026-03-09"


def test_pdf_attachment_text_is_intaked():
    pdf_b64 = base64.b64encode(make_pdf(
        ["Invoice", "Invoice number: INV-9", "Total due: $55.00",
         "Due date: 2026-04-01"])).decode()
    eml = (f"From: billing@acme.example\nSubject: Your invoice\n"
           f"MIME-Version: 1.0\nContent-Type: multipart/mixed; boundary=BB\n\n"
           f"--BB\nContent-Type: text/plain\n\nAttached.\n"
           f"--BB\nContent-Type: application/pdf; name=inv.pdf\n"
           f"Content-Disposition: attachment; filename=inv.pdf\n"
           f"Content-Transfer-Encoding: base64\n\n{pdf_b64}\n--BB--\n").encode()
    r = intake_bytes(eml, "with-pdf.eml")
    assert r["attachments"] == ["inv.pdf"]
    assert r["fields"]["amount"]["value"] == 55.0


@pytest.mark.parametrize("text,expected", [
    ("Date: 2026-03-04", "2026-03-04"),
    ("Date: 4 March 2026", "2026-03-04"),
    ("Date: March 4, 2026", "2026-03-04"),
    ("Date: 03/04/2026", "2026-03-04"),   # ambiguous slash read as MDY
    ("Date: 25/03/2026", "2026-03-25"),   # impossible MDY read as DMY
    ("Date: 04.03.2026", "2026-03-04"),
])
def test_date_formats(text, expected):
    assert find_dates(text)[0]["value"] == expected


@pytest.mark.parametrize("text,expected,currency", [
    ("Total due: $1,234.56", 1234.56, "USD"),
    ("Total due: EUR 99.00", 99.0, "EUR"),
    ("Total due: 99.00 GBP", 99.0, "GBP"),
    ("Subtotal: $10.00\nTax: $1.00\nTotal: $11.00", 11.0, "USD"),
    ("Total due: ($45.00)", -45.0, "USD"),
])
def test_amount_extraction(text, expected, currency):
    amount, cur = extract_amount(text)
    assert amount.value == expected and cur.value == currency


def test_subtotal_alone_is_not_a_total():
    amount, _ = extract_amount("Subtotal: $10.00\nTax: $1.00")
    assert amount is None


def test_contacts_extracted():
    r = intake_bytes(b"From: a@example.com\nSubject: Support request\n\n"
                     b"Ticket ID: TKT-12\nI cannot log in. Call (555) 014-2200 "
                     b"or mail help@example.com. Error on login page.\n", "s.eml")
    assert r["fields"]["email"]["value"] == "help@example.com"
    assert r["fields"]["phone"]["value"] == "(555) 014-2200"
    assert r["fields"]["ticket_id"]["value"] == "TKT-12"


@pytest.mark.parametrize("data", [b"", b"\x00\xff\xfe garbage", b"Subject: x\n\n",
                                  b"From: a@b.c\n\nno subject body"])
def test_malformed_eml_never_crashes(data):
    r = intake_bytes(data, "bad.eml")
    assert r["routing"] in ("auto_accept", "needs_review")


def test_parse_eml_headers():
    doc = parse_eml(INVOICE)
    assert doc.subject == "Invoice INV-2026-1042"
    assert doc.sender == "billing@acme.example"
