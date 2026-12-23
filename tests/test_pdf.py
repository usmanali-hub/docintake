import zlib

import pytest

from docintake import extract_pdf_text, intake_bytes, make_pdf


def test_roundtrip_compressed():
    pdf = make_pdf(["Invoice number: INV-1", "Total due: $10.00"])
    assert extract_pdf_text(pdf) == "Invoice number: INV-1\nTotal due: $10.00"


def test_roundtrip_uncompressed():
    pdf = make_pdf(["Hello (world)", "back\\slash"], compress=False)
    text = extract_pdf_text(pdf)
    assert "Hello (world)" in text and "back\\slash" in text


def test_tj_array_and_hex_string():
    content = b"BT [(Inv) 20 (oice) ] TJ T* <546f74616c> Tj ET"
    stream = zlib.compress(content)
    pdf = (b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(stream)).encode() +
           b" /Filter /FlateDecode >>\nstream\n" + stream +
           b"\nendstream\nendobj\n%%EOF")
    text = extract_pdf_text(pdf)
    assert "Invoice" in text and "Total" in text


@pytest.mark.parametrize("data", [b"", b"not a pdf", b"%PDF-1.4 garbage",
                                  b"%PDF-1.4\nstream\n\x00\x01\x02\nendstream"])
def test_malformed_pdf_never_crashes(data):
    assert isinstance(extract_pdf_text(data), str)


def test_scanned_style_pdf_routes_to_review():
    record = intake_bytes(make_pdf([]), "scan.pdf")
    assert record["routing"] == "needs_review"
    assert any("no extractable text" in i for i in record["issues"])


def test_pdf_invoice_end_to_end():
    pdf = make_pdf(["Invoice", "Invoice number: INV-2026-7",
                    "Invoice date: 2026-03-02", "Due date: 2026-04-01",
                    "Subtotal: $100.00", "Tax: $8.00", "Total due: $108.00"])
    record = intake_bytes(pdf, "inv.pdf")
    assert record["doc_type"] == "invoice"
    assert record["fields"]["amount"]["value"] == 108.0
    assert record["routing"] == "auto_accept"
