"""Validation and routing: auto_accept only when nothing looks off.

Routing is deliberately conservative: a missed auto-accept costs a human
glance, a wrong auto-accept costs a wrong payment/booking. Every review
decision names its reasons.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date

from .types import Document, Field

REQUIRED = {
    "invoice": ["amount", "invoice_number"],
    "receipt": ["amount"],
    "support_request": [],          # sender/subject carry it; ticket optional
    "meeting_invite": ["date"],
    "shipping_notice": ["tracking_number"],
    "other": [],
}
MAX_PLAUSIBLE_AMOUNT = 1_000_000


def content_hash(doc: Document) -> str:
    """Hash of normalised content: whitespace/case/quote-prefix insensitive."""
    text = doc.subject + "\n" + doc.text
    lines = [re.sub(r"\s+", " ", line.strip().lstrip(">").strip()).lower()
             for line in text.splitlines()]
    normalised = "\n".join(line for line in lines if line)
    return hashlib.sha256(normalised.encode()).hexdigest()


def validate(doc: Document, doc_type: str, classification: dict,
             fields: dict[str, Field],
             seen_hashes: dict[str, str] | None = None) -> dict:
    issues: list[str] = []
    if not doc.text.strip():
        issues.append("no extractable text (scanned/image PDF or empty body)")
    if classification["confidence"] < 0.6:
        issues.append(f"low classification confidence "
                      f"{classification['confidence']:.2f} for {doc_type}")
    for required in REQUIRED.get(doc_type, []):
        if required not in fields:
            issues.append(f"missing required field: {required}")
    amount = fields.get("amount")
    if amount is not None:
        if amount.value <= 0:
            issues.append(f"non-positive amount {amount.value} "
                          f"(credit note or extraction error)")
        elif amount.value > MAX_PLAUSIBLE_AMOUNT:
            issues.append(f"amount {amount.value} above sanity ceiling "
                          f"{MAX_PLAUSIBLE_AMOUNT}")
        if amount.confidence < 0.6:
            issues.append(f"low amount confidence {amount.confidence:.2f}")
        if "currency" not in fields:
            issues.append("amount without currency")
    subtotal, tax = fields.get("subtotal"), fields.get("tax")
    if amount and subtotal and tax:
        expected = round(subtotal.value + tax.value, 2)
        shipping = fields.get("shipping_cost")
        discount = fields.get("discount")
        if shipping:
            expected = round(expected + shipping.value, 2)
        if discount:
            expected = round(expected - abs(discount.value), 2)
        if abs(expected - amount.value) > 0.02:
            issues.append(f"total {amount.value} != subtotal+tax"
                          f"(+/-shipping/discount) {expected}")
    parsed_dates = {}
    for name in ("date", "due_date"):
        if name in fields:
            try:
                parsed_dates[name] = date.fromisoformat(fields[name].value)
            except (ValueError, TypeError):
                issues.append(f"unparseable {name}: {fields[name].value}")
            else:
                if not 2000 <= parsed_dates[name].year <= 2100:
                    issues.append(f"{name} year out of range: {fields[name].value}")
    if ("date" in parsed_dates and "due_date" in parsed_dates
            and doc_type == "invoice"
            and parsed_dates["due_date"] < parsed_dates["date"]):
        issues.append("due_date before invoice date")
    digest = content_hash(doc)
    duplicate_of = None
    if seen_hashes is not None:
        if digest in seen_hashes:
            duplicate_of = seen_hashes[digest]
            issues.append(f"duplicate of {duplicate_of}")
        else:
            seen_hashes[digest] = doc.source_name or digest[:12]
    return {"routing": "needs_review" if issues else "auto_accept",
            "issues": issues, "content_hash": digest,
            "duplicate_of": duplicate_of}
