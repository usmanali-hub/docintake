"""Turn raw bytes into a Document: .eml via stdlib email, PDF via pdf.py."""
from __future__ import annotations

import html
import re
from email import policy
from email.parser import BytesParser

from .pdf import extract_pdf_text
from .types import Document

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)


def strip_html(markup: str) -> str:
    text = _SCRIPT_RE.sub(" ", markup)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text).strip()


def parse_eml(data: bytes, source_name: str = "") -> Document:
    """Parse an .eml. Malformed input degrades to plain text, never raises."""
    try:
        msg = BytesParser(policy=policy.default).parsebytes(data)
    except Exception:
        return Document("eml", data.decode("utf-8", errors="replace"),
                        source_name=source_name)
    subject = str(msg.get("Subject", "") or "")
    sender = str(msg.get("From", "") or "")
    date_header = str(msg.get("Date", "") or "")
    plain: list[str] = []
    html_parts: list[str] = []
    attachments: list[str] = []
    try:
        parts = list(msg.walk()) if msg.is_multipart() else [msg]
    except Exception:
        parts = [msg]
    for part in parts:
        try:
            ctype = part.get_content_type()
            filename = part.get_filename()
            if filename:
                attachments.append(filename)
                if ctype == "application/pdf" or filename.lower().endswith(".pdf"):
                    payload = part.get_payload(decode=True) or b""
                    pdf_text = extract_pdf_text(payload)
                    if pdf_text:
                        plain.append(pdf_text)
                continue
            if ctype == "text/plain":
                plain.append(part.get_content())
            elif ctype == "text/html":
                html_parts.append(strip_html(part.get_content()))
        except Exception:
            continue
    text = "\n".join(p.strip() for p in plain if p and p.strip())
    if not text and html_parts:
        text = "\n".join(html_parts)
    if not text and not msg.is_multipart():
        try:
            payload = msg.get_payload(decode=True)
            if payload:
                text = payload.decode("utf-8", errors="replace")
        except Exception:
            pass
    return Document("eml", text.strip(), subject=subject, sender=sender,
                    date_header=date_header, attachments=attachments,
                    source_name=source_name)


def parse_pdf(data: bytes, source_name: str = "") -> Document:
    text = extract_pdf_text(data)
    subject = sender = ""
    for line in text.splitlines()[:12]:
        m = re.match(r"(?i)\s*subject\s*:\s*(.+)", line)
        if m and not subject:
            subject = m.group(1).strip()
        m = re.match(r"(?i)\s*from\s*:\s*(.+)", line)
        if m and not sender:
            sender = m.group(1).strip()
    return Document("pdf", text, subject=subject, sender=sender,
                    source_name=source_name)


def parse_bytes(data: bytes, source_name: str = "") -> Document:
    """Dispatch on magic bytes first, then filename, then plain text."""
    name = source_name.lower()
    if data[:5] == b"%PDF-" or name.endswith(".pdf"):
        return parse_pdf(data, source_name)
    if name.endswith(".eml") or re.search(
            rb"(?im)^(from|subject|date|mime-version|content-type)\s*:", data[:4096]):
        return parse_eml(data, source_name)
    return Document("text", data.decode("utf-8", errors="replace"),
                    source_name=source_name)
