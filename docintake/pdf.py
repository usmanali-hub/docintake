"""Minimal text-layer PDF support, stdlib only.

Extractor scope, stated plainly: uncompressed and FlateDecode content
streams, literal strings shown with Tj, string arrays shown with TJ,
hex strings shown with Tj, and line breaks from Td/TD/T*. That covers
simple generated PDFs (invoices/receipts from billing systems often look
like this). It does NOT do OCR, scanned/image PDFs, encrypted PDFs,
object streams, custom font encodings (ToUnicode CMaps), or layout
reconstruction beyond line order. Text in such files comes back empty or
garbled, and the pipeline routes empty text to human review.

The generator writes the same simple dialect, so tests and the demo can
round-trip generate -> extract without a binary fixture in the repo.
"""
from __future__ import annotations

import re
import zlib

_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)


def _unescape_literal(raw: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):  # backslash
            nxt = raw[i + 1]
            mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
                       ord("("): 40, ord(")"): 41, ord("\\"): 92}
            if nxt in mapping:
                out.append(mapping[nxt])
                i += 2
            elif 48 <= nxt <= 55:  # up to 3 octal digits
                j = i + 1
                digits = b""
                while j < len(raw) and len(digits) < 3 and 48 <= raw[j] <= 55:
                    digits += bytes([raw[j]])
                    j += 1
                out.append(int(digits, 8) & 0xFF)
                i = j
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(c)
            i += 1
    return out.decode("latin-1", errors="replace")


def _literal_strings(segment: bytes) -> list[str]:
    """All (...) literal strings in a content-stream segment, nesting aware."""
    strings, i, n = [], 0, len(segment)
    while i < n:
        if segment[i] == 0x28:  # (
            depth, j, buf = 1, i + 1, bytearray()
            while j < n and depth:
                c = segment[j]
                if c == 0x5C and j + 1 < n:
                    buf += segment[j:j + 2]
                    j += 2
                    continue
                if c == 0x28:
                    depth += 1
                elif c == 0x29:
                    depth -= 1
                    if depth == 0:
                        break
                buf.append(c)
                j += 1
            strings.append(_unescape_literal(bytes(buf)))
            i = j + 1
        else:
            i += 1
    return strings


def _content_to_text(content: bytes) -> str:
    lines: list[str] = []
    current: list[str] = []

    def flush():
        if current:
            lines.append("".join(current).rstrip())
            current.clear()

    # Tokenise the operators we understand, in stream order.
    token_re = re.compile(
        rb"\[(?P<array>.*?)\]\s*TJ"
        rb"|<(?P<hex>[0-9A-Fa-f\s]+)>\s*Tj"
        rb"|(?P<lit>\((?:\\.|[^\\()])*\))\s*Tj"
        rb"|(?P<move>-?[\d.]+\s+-?[\d.]+\s+T[dD])"
        rb"|(?P<star>T\*)"
        rb"|(?P<quote>'|\" )",
        re.DOTALL,
    )
    for m in token_re.finditer(content):
        if m.group("array") is not None:
            current.append("".join(_literal_strings(m.group("array"))))
        elif m.group("hex") is not None:
            hexs = re.sub(rb"\s", b"", m.group("hex"))
            if len(hexs) % 2:
                hexs += b"0"
            try:
                current.append(bytes.fromhex(hexs.decode()).decode("latin-1"))
            except ValueError:
                pass
        elif m.group("lit") is not None:
            current.extend(_literal_strings(m.group("lit")))
        elif m.group("move") is not None or m.group("star") is not None:
            # A vertical move starts a new line; a pure horizontal move
            # (dy == 0) is a column gap, kept as a space.
            if m.group("move") is not None:
                dy = float(m.group("move").split()[1])
                if dy == 0:
                    current.append(" ")
                    continue
            flush()
    flush()
    return "\n".join(line for line in lines if line.strip())


def extract_pdf_text(data: bytes) -> str:
    """Extract text from a simple text-layer PDF. Returns '' if none found.

    Never raises on malformed input: a bad stream is skipped, a non-PDF
    returns ''.
    """
    if not data or b"%PDF" not in data[:1024]:
        return ""
    pages: list[str] = []
    for m in _STREAM_RE.finditer(data):
        raw = m.group(1)
        content = None
        for candidate in (raw, raw.strip()):
            try:
                content = zlib.decompress(candidate)
                break
            except zlib.error:
                continue
        if content is None:
            content = raw  # assume uncompressed
        if b"Tj" in content or b"TJ" in content:
            text = _content_to_text(content)
            if text:
                pages.append(text)
    return "\n".join(pages)


def _escape_literal(text: str) -> str:
    return (text.replace("\\", "\\\\").replace("(", "\\(")
            .replace(")", "\\)"))


def make_pdf(lines: list[str], compress: bool = True) -> bytes:
    """Generate a one-page text PDF in the dialect extract_pdf_text reads."""
    ops = ["BT /F1 11 Tf 56 760 Td 15 TL"]
    for i, line in enumerate(lines):
        safe = _escape_literal(line.replace("€", "EUR "))  # Helvetica latin-1 has no euro sign.encode("latin-1", errors="replace").decode("latin-1")
        if i:
            ops.append("T*")
        ops.append(f"({safe}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1", errors="replace")
    if compress:
        stream_data = zlib.compress(stream)
        filter_decl = " /Filter /FlateDecode"
    else:
        stream_data = stream
        filter_decl = ""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream_data)).encode() + filter_decl.encode()
        + b" >>\nstream\n" + stream_data + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)
