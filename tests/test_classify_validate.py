import pytest

from docintake import classify, intake_bytes, intake_paths
from docintake.baseline import baseline_intake


@pytest.mark.parametrize("subject,body,expected", [
    ("Invoice 12", "Amount due $10. Due date soon.", "invoice"),
    ("Your receipt", "Payment received. Thank you for your purchase.", "receipt"),
    ("Help", "Support ticket: I cannot log in, error shown.", "support_request"),
    ("Sync", "Meeting invite. Agenda attached. Please RSVP.", "meeting_invite"),
    ("Shipped", "Tracking number TRK1. Package dispatched.", "shipping_notice"),
    ("Newsletter", "Monthly news and product tips.", "other"),
    ("Receipt for invoice INV-1", "Payment received, thank you for your payment.", "receipt"),
])
def test_classifier(subject, body, expected):
    result = classify(subject, body)
    assert result["doc_type"] == expected
    assert result["reasons"]


def _eml(subject, body):
    return (f"From: a@example.com\nSubject: {subject}\n"
            f"Date: Mon, 02 Mar 2026 09:00:00 +0000\n\n{body}\n").encode()


def test_missing_required_field_routes_to_review():
    r = intake_bytes(_eml("Invoice", "Invoice attached. Total due: $10.00"),
                     "i.eml")
    assert r["routing"] == "needs_review"
    assert any("invoice_number" in i for i in r["issues"])


def test_total_mismatch_routes_to_review():
    r = intake_bytes(_eml("Invoice INV-1",
                          "Invoice number: INV-1\nSubtotal: $100.00\n"
                          "Tax: $8.00\nTotal due: $999.00"), "i.eml")
    assert r["routing"] == "needs_review"
    assert any("!=" in i for i in r["issues"])


def test_huge_amount_routes_to_review():
    r = intake_bytes(_eml("Invoice INV-1",
                          "Invoice number: INV-1\nTotal due: $9,999,999.00"),
                     "i.eml")
    assert r["routing"] == "needs_review"


def test_due_before_issue_routes_to_review():
    r = intake_bytes(_eml("Invoice INV-1",
                          "Invoice number: INV-1\nInvoice date: 2026-03-10\n"
                          "Due date: 2026-03-01\nTotal due: $10.00"), "i.eml")
    assert r["routing"] == "needs_review"
    assert any("due_date before" in i for i in r["issues"])


def test_duplicate_detection_in_batch(tmp_path):
    data = _eml("Your receipt",
                "Receipt\nOrder number: ORD-1\nDate: 2026-03-02\n"
                "Total paid: $10.00\nThank you for your purchase.")
    (tmp_path / "a.eml").write_bytes(data)
    (tmp_path / "b.eml").write_bytes(data.replace(b"Total paid", b"Total  paid"))
    records = intake_paths([tmp_path])
    assert records[0]["routing"] == "auto_accept"
    assert records[1]["duplicate_of"] == "a.eml"
    assert records[1]["routing"] == "needs_review"


def test_meeting_without_date_routes_to_review():
    r = intake_bytes(_eml("Meeting invite",
                          "You are invited to a meeting. Agenda: plans. "
                          "Please RSVP."), "m.eml")
    assert r["doc_type"] == "meeting_invite"
    assert r["routing"] == "needs_review"


def test_baseline_is_naive_first_match():
    r = baseline_intake(_eml("Invoice INV-1",
                             "Invoice number: INV-1\nSubtotal: $100.00\n"
                             "Total due: $108.00"), "i.eml")
    assert r["fields"]["amount"]["value"] == 100.0  # first amount, wrong one
    assert r["routing"] == "auto_accept"
