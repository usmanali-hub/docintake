"""Shared types: a parsed Document in, a structured Record out."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Document:
    source_kind: str            # "eml" | "pdf" | "text"
    text: str                   # body text the extractors read
    subject: str = ""
    sender: str = ""
    date_header: str = ""       # raw Date header, if any
    attachments: list[str] = field(default_factory=list)
    source_name: str = ""

    @property
    def full_text(self) -> str:
        head = "\n".join(x for x in (self.subject, self.sender) if x)
        return (head + "\n" + self.text) if head else self.text


@dataclass
class Field:
    value: object
    confidence: float           # 0..1, heuristic, not calibrated probability
    snippet: str = ""           # source text the value came from
    span: tuple[int, int] | None = None   # offsets into Document.text

    def as_dict(self) -> dict:
        return {"value": self.value, "confidence": round(self.confidence, 3),
                "snippet": self.snippet,
                "span": list(self.span) if self.span else None}
