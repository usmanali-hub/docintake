import json

from docintake import make_pdf
from docintake.cli import main


def test_cli_intake_file(tmp_path, capsys):
    path = tmp_path / "inv.eml"
    path.write_bytes(b"From: billing@acme.example\nSubject: Invoice INV-1\n\n"
                     b"Invoice number: INV-1\nTotal due: $10.00\n"
                     b"Due date: 2026-04-01\n")
    assert main(["intake", str(path)]) == 0
    records = json.loads(capsys.readouterr().out)
    assert records[0]["doc_type"] == "invoice"
    assert records[0]["fields"]["amount"]["value"] == 10.0


def test_cli_intake_directory(tmp_path, capsys):
    (tmp_path / "a.eml").write_bytes(
        b"From: a@example.com\nSubject: Newsletter\n\nMonthly news.\n")
    (tmp_path / "b.pdf").write_bytes(make_pdf(
        ["Receipt", "Total paid: $5.00", "Thank you for your purchase."]))
    (tmp_path / "ignore.txt").write_text("not intaked")
    assert main(["intake", str(tmp_path)]) == 0
    records = json.loads(capsys.readouterr().out)
    assert len(records) == 2


def test_cli_demo(capsys):
    assert main(["demo"]) == 0
    records = json.loads(capsys.readouterr().out)
    assert [r["doc_type"] for r in records] == ["invoice", "receipt"]
    assert all(r["routing"] == "auto_accept" for r in records)


def test_cli_missing_file_returns_error(capsys):
    assert main(["intake", "/nonexistent/nope.eml"]) == 2
