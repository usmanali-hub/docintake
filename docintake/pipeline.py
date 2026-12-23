"""Intake pipeline: bytes/file -> structured record dict."""
from __future__ import annotations

from pathlib import Path

from .classify import classify
from .extract import extract_fields
from .parse import parse_bytes
from .types import Document
from .validate import validate


def intake_document(doc: Document,
                    seen_hashes: dict[str, str] | None = None) -> dict:
    classification = classify(doc.subject, doc.text)
    doc_type = classification["doc_type"]
    fields = extract_fields(doc, doc_type)
    validation = validate(doc, doc_type, classification, fields, seen_hashes)
    return {
        "source": doc.source_name,
        "source_kind": doc.source_kind,
        "doc_type": doc_type,
        "classification": classification,
        "fields": {name: f.as_dict() for name, f in sorted(fields.items())},
        "attachments": doc.attachments,
        "routing": validation["routing"],
        "issues": validation["issues"],
        "content_hash": validation["content_hash"],
        "duplicate_of": validation["duplicate_of"],
    }


def intake_bytes(data: bytes, source_name: str = "",
                 seen_hashes: dict[str, str] | None = None) -> dict:
    return intake_document(parse_bytes(data, source_name), seen_hashes)


def intake_file(path: str | Path,
                seen_hashes: dict[str, str] | None = None) -> dict:
    p = Path(path)
    return intake_bytes(p.read_bytes(), p.name, seen_hashes)


def intake_paths(paths: list[str | Path]) -> list[dict]:
    """Batch intake with duplicate detection across the batch."""
    seen: dict[str, str] = {}
    records = []
    for path in paths:
        p = Path(path)
        if p.is_dir():
            files = sorted(f for f in p.rglob("*")
                           if f.suffix.lower() in (".eml", ".pdf"))
            records.extend(intake_file(f, seen) for f in files)
        else:
            records.append(intake_file(p, seen))
    return records
