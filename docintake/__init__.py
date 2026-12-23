"""docintake: email and PDF intake to structured data, stdlib only."""
from .classify import TYPES, classify
from .parse import parse_bytes, parse_eml, parse_pdf
from .pdf import extract_pdf_text, make_pdf
from .pipeline import intake_bytes, intake_document, intake_file, intake_paths

__all__ = ["TYPES", "classify", "parse_bytes", "parse_eml", "parse_pdf",
           "extract_pdf_text", "make_pdf", "intake_bytes", "intake_document",
           "intake_file", "intake_paths"]
__version__ = "0.1.0"
