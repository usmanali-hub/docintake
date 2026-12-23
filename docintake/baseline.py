"""Naive baseline: the first attempt someone writes in an afternoon.

Keyword classify (first keyword that matches, fixed order), first dollar
amount, first ISO-or-US date, first identifier-shaped token, and every
document auto-accepted. Kept in the repo so the improvement claim in the
README is reproducible on the same eval set.
"""
from __future__ import annotations

import re

from .parse import parse_bytes

_KEYWORDS = [("invoice", "invoice"), ("receipt", "receipt"),
             ("support_request", "support"), ("meeting_invite", "meeting"),
             ("shipping_notice", "tracking")]
_AMOUNT_RE = re.compile(r"\$\s?([\d,]+\.\d{2})")
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b")
_ID_RE = re.compile(r"\b([A-Z]{2,4}-\d[\w-]*)\b")


def baseline_intake(data: bytes, source_name: str = "") -> dict:
    doc = parse_bytes(data, source_name)
    text = doc.subject + "\n" + doc.text
    low = text.lower()
    doc_type = "other"
    for dtype, keyword in _KEYWORDS:
        if keyword in low:
            doc_type = dtype
            break
    fields: dict[str, dict] = {}
    m = _AMOUNT_RE.search(text)
    if m:
        fields["amount"] = {"value": float(m.group(1).replace(",", ""))}
        fields["currency"] = {"value": "USD"}
    m = _DATE_RE.search(text)
    if m:
        raw = m.group(1)
        if "/" in raw:
            mo, d, y = raw.split("/")
            raw = f"{y}-{int(mo):02d}-{int(d):02d}"
        fields["date"] = {"value": raw}
    m = _ID_RE.search(text)
    if m:
        id_name = {"invoice": "invoice_number", "receipt": "order_number",
                   "shipping_notice": "tracking_number",
                   "support_request": "ticket_id"}.get(doc_type)
        if id_name:
            fields[id_name] = {"value": m.group(1)}
    return {"source": source_name, "doc_type": doc_type, "fields": fields,
            "routing": "auto_accept", "issues": []}
