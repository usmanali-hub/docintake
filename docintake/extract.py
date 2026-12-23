"""Field extraction: amounts, dates, identifiers, contacts.

Every field carries a confidence and the snippet it came from. The core
idea over the baseline: candidates are scored by their label context
("Total due" beats "Subtotal", "Due date" beats the forwarded header
date, amounts after a sign-off are penalised), not taken first-match.
"""
from __future__ import annotations

import re
from datetime import date

from .types import Document, Field

CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY",
              "USD": "USD", "EUR": "EUR", "GBP": "GBP", "PKR": "PKR",
              "CAD": "CAD", "AUD": "AUD", "INR": "INR", "Rs": "PKR"}

_AMOUNT_RE = re.compile(
    r"(?P<neg>\()?\s*(?P<cur1>[$€£¥]|USD|EUR|GBP|PKR|CAD|AUD|INR|Rs\.?)?\s*"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+\.\d{2}|\d+)"
    r"\s*(?P<cur2>USD|EUR|GBP|PKR|CAD|AUD|INR)?\s*(?(neg)\))",
)
# A bare integer with no currency and no decimals is usually a quantity,
# a year, or part of an identifier — require currency or cents.
_TOTAL_LABELS = [
    (r"grand total", 60), (r"total due", 60), (r"amount due", 60),
    (r"balance due", 60), (r"total payable", 55), (r"total paid", 55),
    (r"amount paid", 55), (r"\btotal\b", 45), (r"\bamount\b", 25),
]
_PENALTY_LABELS = [
    (r"subtotal", -70), (r"\btax\b", -60), (r"\bvat\b", -60),
    (r"shipping", -50), (r"discount", -60), (r"credit limit", -80),
    (r"unit price", -50), (r"\bfee\b", -30), (r"change due", -70),
    (r"cash tendered", -70), (r"previous balance", -60),
]
_SIGNOFF_RE = re.compile(
    r"(?im)^\s*(best regards|kind regards|regards|sincerely|thanks,|"
    r"thank you,|--\s*$|sent from my)")


def _line_of(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start:end if end != -1 else len(text)].strip()


def find_amounts(text: str) -> list[dict]:
    signoff = _SIGNOFF_RE.search(text)
    signoff_at = signoff.start() if signoff else len(text) + 1
    found = []
    for m in _AMOUNT_RE.finditer(text):
        cur = m.group("cur1") or m.group("cur2")
        num = m.group("num")
        if not cur and "." not in num:
            continue
        if not cur and re.fullmatch(r"(?:19|20)\d\d\.\d\d", num):
            continue
        try:
            value = float(num.replace(",", ""))
        except ValueError:
            continue
        if m.group("neg"):
            value = -value
        line = _line_of(text, m.start())
        low = line.lower()
        # Label may sit on the previous line ("Total due:\n$500").
        prev_start = text.rfind("\n", 0, max(0, text.rfind("\n", 0, m.start())))
        prev = text[prev_start:m.start()].lower() if prev_start >= 0 else ""
        context = low + " " + prev
        score = 10
        for pattern, weight in _TOTAL_LABELS + _PENALTY_LABELS:
            if re.search(pattern, context):
                score += weight
                break
        if m.start() > signoff_at:
            score -= 80
        found.append({"value": round(value, 2),
                      "currency": CURRENCIES.get((cur or "").rstrip("."), None),
                      "score": score, "span": (m.start(), m.end()),
                      "snippet": line[:120]})
    return found


def extract_amount(text: str) -> tuple[Field, Field] | tuple[None, None]:
    """Best total amount + its currency, scored by label context."""
    candidates = find_amounts(text)
    if not candidates:
        return None, None
    best = max(candidates, key=lambda c: (c["score"], -c["span"][0]))
    if best["score"] < 0:
        return None, None  # only subtotal/tax/signature amounts: no total
    conf = 0.95 if best["score"] >= 55 else 0.8 if best["score"] >= 35 else 0.55
    amount = Field(best["value"], conf, best["snippet"], best["span"])
    currency = None
    if best["currency"]:
        currency = Field(best["currency"], conf, best["snippet"], best["span"])
    return amount, currency


def extract_labelled_amount(text: str, label: str) -> Field | None:
    for c in find_amounts(text):
        if re.search(label, c["snippet"], re.IGNORECASE):
            return Field(c["value"], 0.85, c["snippet"], c["span"])
    return None


_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}
_DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "iso"),
    (re.compile(r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})\b", re.I), "dmy_name"),
    (re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I), "mdy_name"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), "slash"),
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b"), "dot"),
]


def find_dates(text: str) -> list[dict]:
    found = []
    for pattern, kind in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            ambiguous = False
            try:
                if kind == "iso":
                    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                elif kind == "dmy_name":
                    d, mo, y = int(m.group(1)), _MONTHS[m.group(2).lower()[:3]], int(m.group(3))
                elif kind == "mdy_name":
                    mo, d, y = _MONTHS[m.group(1).lower()[:3]], int(m.group(2)), int(m.group(3))
                else:  # slash: MDY unless impossible; dot: European DMY
                    a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    if a > 12 and b <= 12:
                        d, mo = a, b
                    elif b > 12 and a <= 12:
                        mo, d = a, b
                    elif kind == "dot":
                        d, mo, ambiguous = a, b, True
                    else:
                        mo, d, ambiguous = a, b, True
                parsed = date(y, mo, d)
            except (ValueError, KeyError):
                continue
            found.append({"value": parsed.isoformat(), "ambiguous": ambiguous,
                          "span": (m.start(), m.end()),
                          "snippet": _line_of(text, m.start())[:120]})
    found.sort(key=lambda c: c["span"][0])
    # Drop duplicates from overlapping patterns at the same spot.
    deduped, seen_spans = [], set()
    for c in found:
        if c["span"] not in seen_spans:
            seen_spans.add(c["span"])
            deduped.append(c)
    return deduped


def _pick_date(text: str, labels: list[str], exclude_spans=()) -> Field | None:
    candidates = [c for c in find_dates(text) if c["span"] not in exclude_spans]
    if not candidates:
        return None
    for label in labels:
        for c in candidates:
            if re.search(label, c["snippet"], re.IGNORECASE):
                conf = 0.7 if c["ambiguous"] else 0.92
                return Field(c["value"], conf, c["snippet"], c["span"])
    return None


def extract_dates(doc: Document, doc_type: str) -> dict[str, Field]:
    """Primary date + due date, chosen by label per document type."""
    text = doc.text
    fields: dict[str, Field] = {}
    due = _pick_date(text, [r"due", r"pay by", r"payment by"])
    if due:
        fields["due_date"] = due
    primary_labels = {
        "invoice": [r"invoice date", r"issued", r"issue date", r"\bdate\b"],
        "receipt": [r"receipt date", r"\bdate\b", r"paid on"],
        "meeting_invite": [r"\bwhen\b", r"meeting date", r"scheduled", r"\bdate\b", r"\bon\b"],
        "shipping_notice": [r"shipped", r"ship date", r"delivery", r"estimated", r"\bdate\b"],
        "support_request": [r"reported", r"opened", r"\bdate\b"],
        "other": [r"\bdate\b"],
    }.get(doc_type, [r"\bdate\b"])
    primary = _pick_date(text, primary_labels,
                         exclude_spans={due.span} if due else set())
    if primary is None:
        rest = [c for c in find_dates(text)
                if not due or c["span"] != due.span]
        # Forwarded headers carry old dates; prefer a body date over one
        # inside a forwarded block when both exist.
        fwd = re.search(r"(?im)^-+\s*forwarded message", text)
        if fwd:
            body = [c for c in rest if c["span"][0] < fwd.start()]
            rest = body or rest
        if rest:
            c = rest[0]
            primary = Field(c["value"], 0.55 if c["ambiguous"] else 0.65,
                            c["snippet"], c["span"])
    if primary is None and doc.date_header and doc_type not in (
            "meeting_invite", "shipping_notice"):  # header is send date, not event date
        from email.utils import parsedate_to_datetime
        try:
            dt = parsedate_to_datetime(doc.date_header)
            if dt:
                primary = Field(dt.date().isoformat(), 0.6,
                                f"Date: {doc.date_header}", None)
        except (TypeError, ValueError):
            pass
    if primary:
        fields["date"] = primary
    return fields


_ID_RULES = {
    "invoice_number": [
        r"invoice\s*(?:no\.?|number|#|id)?\s*[:#]?\s*([A-Z]{0,4}-?\d[\w/-]*)",
        r"\b(INV-\d{4}-\d+)\b",
    ],
    "order_number": [
        r"order\s*(?:no\.?|number|#|id)?\s*[:#]\s*([A-Z]{0,4}-?\d[\w/-]*)",
        r"\b(ORD-\d+)\b",
    ],
    "tracking_number": [
        r"tracking\s*(?:no\.?|number|#|id)?\s*[:#]?\s*([A-Z0-9][A-Z0-9 -]{5,})",
        r"\b(1Z[A-Z0-9]{16})\b",
        r"\b(TRK-?\d{6,})\b",
    ],
    "ticket_id": [
        r"ticket\s*(?:no\.?|number|#|id)?\s*[:#]\s*([A-Z]{0,4}-?\d[\w/-]*)",
        r"\b(TKT-\d+)\b",
    ],
}


def extract_identifier(text: str, kind: str) -> Field | None:
    for pattern in _ID_RULES.get(kind, []):
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            value = m.group(1).strip().rstrip(".,;")
            if kind == "tracking_number":
                value = value.replace(" ", "")
            if len(value) >= 3 and any(ch.isdigit() for ch in value):
                return Field(value, 0.9, _line_of(text, m.start())[:120],
                             (m.start(1), m.end(1)))
    return None


_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}\b")


def extract_contacts(text: str) -> dict[str, Field]:
    fields: dict[str, Field] = {}
    m = _EMAIL_RE.search(text)
    if m:
        fields["email"] = Field(m.group(0), 0.9,
                                _line_of(text, m.start())[:120], m.span())
    m = _PHONE_RE.search(text)
    if m:
        fields["phone"] = Field(m.group(0), 0.8,
                                _line_of(text, m.start())[:120], m.span())
    return fields


def extract_fields(doc: Document, doc_type: str) -> dict[str, Field]:
    fields: dict[str, Field] = {}
    if doc.sender:
        fields["sender"] = Field(doc.sender, 0.95, f"From: {doc.sender}", None)
    if doc.subject:
        fields["subject"] = Field(doc.subject, 0.95,
                                  f"Subject: {doc.subject}", None)
    fields.update(extract_dates(doc, doc_type))
    if doc_type in ("invoice", "receipt"):
        amount, currency = extract_amount(doc.text)
        if amount:
            fields["amount"] = amount
        if currency:
            fields["currency"] = currency
        for name, label in (("subtotal", r"subtotal"), ("tax", r"\btax\b|\bvat\b"),
                            ("shipping_cost", r"shipping"), ("discount", r"discount")):
            labelled = extract_labelled_amount(doc.text, label)
            if labelled and (not amount or labelled.value != amount.value):
                fields[name] = labelled
    id_kind = {"invoice": "invoice_number", "receipt": "order_number",
               "shipping_notice": "tracking_number",
               "support_request": "ticket_id"}.get(doc_type)
    if id_kind:
        ident = extract_identifier(doc.text, id_kind)
        if ident:
            fields[id_kind] = ident
    if doc_type == "shipping_notice":
        order = extract_identifier(doc.text, "order_number")
        if order:
            fields["order_number"] = order
    fields.update({k: v for k, v in extract_contacts(doc.text).items()
                   if k not in fields})
    return fields
