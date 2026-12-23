"""Generate sample inputs next to this script: sample-invoice.eml and
sample-receipt.pdf. The PDF is generated rather than committed, so the
repo stays text-only. Run: python3 examples/make_samples.py
Then:  python3 -m docintake intake examples/
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from docintake.cli import DEMO_EML, DEMO_PDF_LINES  # noqa: E402
from docintake.pdf import make_pdf  # noqa: E402

here = Path(__file__).parent
(here / "sample-invoice.eml").write_bytes(DEMO_EML)
(here / "sample-receipt.pdf").write_bytes(make_pdf(DEMO_PDF_LINES))
print("wrote sample-invoice.eml and sample-receipt.pdf")
