"""CLI: python -m docintake intake <file.eml|file.pdf|dir> | demo"""
from __future__ import annotations

import argparse
import json
import sys

from .pdf import make_pdf
from .pipeline import intake_bytes, intake_paths

DEMO_EML = b"""From: billing@acme.example
To: accounts@customer.example
Subject: Invoice INV-2026-1042 from Acme Supplies
Date: Mon, 02 Mar 2026 09:00:00 +0000
Content-Type: text/plain; charset=utf-8

Hello,

Invoice number: INV-2026-1042
Invoice date: 2 March 2026
Due date: 1 April 2026

Subtotal: $1,000.00
Tax: $80.00
Total due: $1,080.00

Payment terms: Net 30. Questions: billing@acme.example or (555) 014-2200.

Best regards,
Acme billing
Credit limit on this account: $5,000.00
"""

DEMO_PDF_LINES = [
    "Receipt",
    "Order number: ORD-88123",
    "Date: 2026-03-04",
    "Thank you for your purchase.",
    "Subtotal: $42.00",
    "Tax: $3.36",
    "Total paid: $45.36",
    "Card ending 4242",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="docintake")
    sub = parser.add_subparsers(dest="command", required=True)
    intake = sub.add_parser("intake", help="intake .eml/.pdf files or a directory")
    intake.add_argument("paths", nargs="+")
    sub.add_parser("demo", help="run a sample invoice email + receipt PDF")
    args = parser.parse_args(argv)
    if args.command == "demo":
        seen: dict[str, str] = {}
        records = [intake_bytes(DEMO_EML, "demo-invoice.eml", seen),
                   intake_bytes(make_pdf(DEMO_PDF_LINES), "demo-receipt.pdf", seen)]
        print(json.dumps(records, indent=2))
        return 0
    try:
        records = intake_paths(args.paths)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(records, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
