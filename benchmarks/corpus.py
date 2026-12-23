"""Deterministic labelled eval corpus: 120 documents, 20 per type.

Generated, not collected: templates with systematic variation (date
formats, currencies, .eml vs generated PDF) plus named hard cases —
amounts in signatures, subtotal/tax/total stacks, forwarded headers with
an old invoice number, spelled-out and European-decimal amounts, a
credit note, a vague support mail, a relative meeting date, a newsletter
about invoices. Ground truth includes `clean`: whether auto-accepting
the document would be safe (complete, sane, not a duplicate).
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from docintake.pdf import make_pdf  # noqa: E402

CUR = [("USD", "$"), ("EUR", "€"), ("GBP", "£")]
MONTH = ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"]


def fmt_date(d: date, style: int) -> str:
    if style % 5 == 0:
        return d.isoformat()
    if style % 5 == 1:
        return f"{d.day} {MONTH[d.month - 1]} {d.year}"
    if style % 5 == 2:
        return f"{MONTH[d.month - 1]} {d.day}, {d.year}"
    if style % 5 == 3:
        return f"{d.month:02d}/{d.day:02d}/{d.year}"      # US MDY
    return f"{d.day:02d}/{d.month:02d}/{d.year}" if d.day > 12 else \
        f"{d.month:02d}/{d.day:02d}/{d.year}"


def money(value: float, symbol: str) -> str:
    return f"{symbol}{value:,.2f}"


def eml(subject: str, body: str, sender: str = "sender@example.com",
        header_date: str = "Mon, 02 Mar 2026 09:00:00 +0000") -> bytes:
    return (f"From: {sender}\nTo: intake@example.com\nSubject: {subject}\n"
            f"Date: {header_date}\nContent-Type: text/plain; charset=utf-8\n\n"
            f"{body}\n").encode()


def case(name, data, doc_type, clean=True, **truth):
    truth = {"doc_type": doc_type, "clean": clean, **truth}
    return {"name": name, "data": data, "truth": truth}


def invoices() -> list[dict]:
    out = []
    for i in range(20):
        code, sym = CUR[i % 3]
        subtotal = round(120 + 137.5 * i, 2)
        tax = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)
        issued = date(2026, 3, 2) + timedelta(days=i)
        due = issued + timedelta(days=30)
        inv = f"INV-2026-{1000 + i}"
        if i % 7 == 6:
            inv = str(8800 + i)
        lines = [f"Invoice number: {inv}",
                 f"Invoice date: {fmt_date(issued, i)}"]
        if i != 6:
            lines.append(f"Due date: {fmt_date(due, i + 1)}")
        lines += [f"Subtotal: {money(subtotal, sym)}",
                  f"Tax: {money(tax, sym)}",
                  f"Total due: {money(total, sym)}",
                  "Payment terms: Net 30.",
                  "Questions: billing@acme.example"]
        clean, truth_total = True, total
        if i == 3:
            lines[5] = f"Total due: {money(total + 50, sym)}"
            truth_total, clean = round(total + 50, 2), False  # arithmetic mismatch
        if i == 7:
            lines[0] = "Invoice from Acme Supplies"
            inv, clean = None, False
        if i == 9:
            lines[2] = f"Due date: {fmt_date(issued - timedelta(days=5), i)}"
            due, clean = issued - timedelta(days=5), False
        if i == 13:
            lines[5] = f"Total due: {money(2_500_000, sym)}"
            truth_total, clean = 2_500_000.0, False
        if i == 15:
            lines[0] = f"Credit note against invoice {inv}"
            lines[5] = f"Total due: ({money(450, sym)})"
            truth_total, clean = -450.0, False
        if i == 17:
            lines[5] = "Total due: one thousand two hundred dollars"
            truth_total, code = 1200.0, "USD"
        if i == 19:
            lines[5] = "Total due: 1.234,56 EUR"
            truth_total, code = 1234.56, "EUR"
        if i % 5 == 4:  # total-only invoice, no subtotal/tax stack
            lines = [l for l in lines if not l.startswith(("Subtotal", "Tax"))]
        body = "\n".join(lines)
        if i % 3 == 0:
            body += f"\n\nBest regards,\nAcme billing\nCredit limit: {money(9999, sym)}"
        if i in (5, 11):
            body = ("----- Forwarded message -----\n"
                    "From: billing@acme.example\nDate: 5 January 2026\n"
                    "Invoice INV-2025-9999 was attached last month.\n\n" + body)
        subject = f"Invoice {inv or ''} from Acme Supplies".strip()
        data = make_pdf([subject] + body.splitlines()) if i % 4 == 3 \
            else eml(subject, body, "billing@acme.example")
        ext = "pdf" if i % 4 == 3 else "eml"
        out.append(case(f"invoice-{i:02d}.{ext}", data, "invoice", clean,
                        amount=truth_total, currency=code,
                        date=issued.isoformat(),
                        due_date=None if i == 6 else due.isoformat(),
                        invoice_number=inv))
    return out


def receipts() -> list[dict]:
    out = []
    for i in range(20):
        code, sym = CUR[i % 3]
        subtotal = round(18 + 11.25 * i, 2)
        tax = round(subtotal * 0.08, 2)
        total = round(subtotal + tax, 2)
        day = date(2026, 3, 1) + timedelta(days=i)
        order = f"ORD-{70000 + i}"
        lines = ["Receipt", f"Order number: {order}",
                 f"Date: {fmt_date(day, i)}",
                 "Thank you for your purchase.",
                 f"Subtotal: {money(subtotal, sym)}",
                 f"Tax: {money(tax, sym)}",
                 f"Total paid: {money(total, sym)}",
                 "Card ending 4242"]
        clean, truth_total = True, total
        if i % 3 == 0:
            lines += [f"Cash tendered: {money(total + 20, sym)}",
                      f"Change due: {money(20, sym)}"]
        if i == 6:
            lines[1] = "Store copy"
            order = None
        if i == 8:
            lines[6] = "Total paid: forty-five dollars"
            truth_total, code = 45.0, "USD"
        if i == 10:
            lines.insert(1, "Receipt for invoice INV-2026-5555, now paid.")
        if i == 14:
            lines[6] = f"Total paid: ({money(total, sym)})"
            lines[0] = "Refund receipt"
            truth_total, clean = -total, False
        if i % 5 == 2:  # total-only receipt
            lines = [l for l in lines if not l.startswith(("Subtotal", "Tax"))]
        subject = "Your receipt"
        data = make_pdf(lines) if i % 4 == 1 else eml(subject, "\n".join(lines),
                                                      "receipts@shop.example")
        ext = "pdf" if i % 4 == 1 else "eml"
        out.append(case(f"receipt-{i:02d}.{ext}", data, "receipt", clean,
                        amount=truth_total, currency=code,
                        date=day.isoformat(), order_number=order))
    # Exact duplicate of receipt-02, later in the batch.
    dup = dict(out[2])
    dup["name"] = "receipt-02-duplicate.eml"
    dup["truth"] = {**out[2]["truth"], "clean": False}
    out[18] = dup
    return out


def support() -> list[dict]:
    issues = ["cannot log in to the dashboard", "export crashes with an error",
              "the invoice page shows an error", "password reset is not working",
              "sync bug loses attachments", "the meeting link is not working"]
    out = []
    for i in range(20):
        day = date(2026, 3, 2) + timedelta(days=i)
        ticket = f"TKT-{4000 + i}" if i % 4 != 3 else None
        lines = ["Hello support team,",
                 f"I {issues[i % len(issues)]} since this morning.",
                 f"Reported: {fmt_date(day, i)}",
                 "Please fix this or advise. Contact: user@example.com"]
        if ticket:
            lines.insert(1, f"Ticket ID: {ticket}")
        clean = True
        if i == 17:
            lines = ["Hello,", "Something is wrong with my account.",
                     "Please advise.", f"Reported: {fmt_date(day, i)}"]
            ticket, clean = None, False
        subject = "Account problem" if i == 17 else f"Support request: {issues[i % len(issues)]}"
        out.append(case(f"support-{i:02d}.eml",
                        eml(subject, "\n".join(lines), "user@example.com"),
                        "support_request", clean, date=day.isoformat(),
                        ticket_id=ticket))
    return out


def meetings() -> list[dict]:
    out = []
    for i in range(20):
        day = date(2026, 3, 9) + timedelta(days=i)
        lines = ["You are invited to a meeting.",
                 f"When: {fmt_date(day, i)} at 10:00",
                 "Agenda: roadmap, budget, hiring.",
                 "Attendees: ana@example.com, ben@example.com",
                 "Please RSVP. Join via the meeting link."]
        clean, truth_date = True, day.isoformat()
        if i == 7:
            lines[2] = "Agenda: review invoice totals and payment terms."
        if i == 11:
            lines[1] = "When: to be confirmed"
            truth_date, clean = None, False
        if i == 15:
            lines[1] = "When: next Tuesday at 10:00"
            truth_date = "2026-03-10"
        if i in (4, 12):
            old = day - timedelta(days=7)
            lines.insert(1, f"Rescheduled from {fmt_date(old, 1)}.")
        subject = "Meeting invite: weekly sync"
        data = make_pdf([subject] + lines) if i % 5 == 4 else \
            eml(subject, "\n".join(lines), "organiser@example.com")
        ext = "pdf" if i % 5 == 4 else "eml"
        out.append(case(f"meeting-{i:02d}.{ext}", data, "meeting_invite",
                        clean, date=truth_date))
    return out


def shipping() -> list[dict]:
    out = []
    for i in range(20):
        shipped = date(2026, 3, 2) + timedelta(days=i)
        estimate = shipped + timedelta(days=4)
        tracking = f"TRK{900000 + i}" if i % 3 else f"1Z999AA1012345{i:04d}"
        order = f"ORD-{60000 + i}"
        shown_tracking = tracking
        if i == 9:
            tracking = "1Z999AA10123456784"
            shown_tracking = "1Z 999 AA1 0123 4567 84"
        lines = ["Your package has shipped.",
                 f"Order number: {order}",
                 f"Tracking number: {shown_tracking}",
                 "Carrier: ExamplePost",
                 f"Shipped: {fmt_date(shipped, i)}",
                 f"Delivery estimate: {fmt_date(estimate, i + 2)}"]
        clean = True
        if i == 5:
            lines.insert(1, "This email is your receipt for the order.")
        if i == 12:
            lines[2] = "Tracking details to follow."
            tracking, clean = None, False
        subject = "Your order has shipped"
        data = make_pdf([subject] + lines) if i % 4 == 2 else \
            eml(subject, "\n".join(lines), "shipping@shop.example")
        ext = "pdf" if i % 4 == 2 else "eml"
        out.append(case(f"shipping-{i:02d}.{ext}", data, "shipping_notice",
                        clean, date=shipped.isoformat(),
                        tracking_number=tracking, order_number=order))
    return out


def other() -> list[dict]:
    topics = [
        ("March newsletter", "Our March newsletter: product news, tips, "
         "and a customer story. Plans start at $49 per month."),
        ("Holiday hours", "Our office is closed on public holidays. "
         "Normal hours resume the next business day."),
        ("Product update", "Version 4.2 is live with faster search and "
         "new keyboard shortcuts."),
        ("Customer survey", "Tell us how we are doing in this two-minute "
         "survey. Your answers shape the roadmap."),
        ("Webinar announcement", "Join us for a webinar on data quality "
         "next month. Registration is open on our site."),
        ("Office move", "We are moving offices in June. Our phone number "
         "stays the same."),
    ]
    out = []
    for i in range(20):
        subject, body = topics[i % len(topics)]
        day = date(2026, 3, 2) + timedelta(days=i)
        body = body + f"\nPublished: {fmt_date(day, i)}"
        clean = True
        if i == 16:
            subject = "Invoice processing tips"
            body = ("Five ways to process an invoice faster: check the "
                    "invoice number, the due date, and the amount due "
                    f"before payment.\nPublished: {fmt_date(day, i)}")
            clean = False
        out.append(case(f"other-{i:02d}.eml",
                        eml(subject, body, "news@example.com"),
                        "other", clean, date=day.isoformat()))
    return out


def build_corpus() -> list[dict]:
    corpus = invoices() + receipts() + support() + meetings() + shipping() + other()
    assert len(corpus) == 120, len(corpus)
    return corpus
