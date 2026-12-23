# docintake

Email and PDF intake to structured data — classify each document, extract its fields with confidence and source snippets, validate, and route to auto-accept or human review, stdlib-only Python.

Input is a raw `.eml` (parsed with the stdlib `email` package, multipart/base64/HTML-only and PDF attachments included) or a text-layer PDF (a minimal extractor written for this repo: uncompressed and FlateDecode streams, `Tj`/`TJ` text operators, stdlib `zlib`). Output is one JSON record per document: type with the rules that fired, fields each carrying value, confidence, snippet and character span, validation issues, a content hash for duplicate detection, and the routing decision with reasons. Nothing here calls a model; it is deterministic parsing, scored rules, and validation, measured below against a naive baseline.

## Results

Evaluation set: 120 generated labelled documents in `benchmarks/corpus.py` (20 each of invoice, receipt, support request, meeting invite, shipping notice, other; a mix of `.eml` strings and generated PDFs, five date formats, USD/EUR/GBP). The corpus is synthetic and self-authored — templates with systematic variation plus named hard cases: amounts in signatures, subtotal/tax/total stacks, forwarded headers carrying an old invoice number, spelled-out amounts, a European-decimal amount, a credit note, a vague support mail, a relative meeting date, a newsletter about invoices, and an exact duplicate. Ground truth includes whether auto-accepting each document would be safe ("clean": complete, sane amounts/dates, not a duplicate). Baseline: a naive first attempt (`docintake/baseline.py`) — first-keyword classification in fixed order, first dollar amount, first ISO-or-US date, first identifier-shaped token, everything auto-accepted. Same documents, same labels, both arms. Field precision is correct/predicted-present, recall is correct/truth-present (exact match). Latency is CPU time per document (`time.process_time`), 20 repeats after warmup, on the build machine; order-of-magnitude only. Full output, including every docintake error, in `benchmarks/results.json`.

| Metric | docintake | baseline |
|---|---:|---:|
| Classification accuracy | 118/120 (0.983) | 112/120 (0.933) |
| Routing precision (auto-accepted that were clean) | 86/86 (1.000) | 109/120 (0.908) |
| Routing coverage (auto-accepted share) | 0.717 | 1.000 |
| Mean / p95 ms per document | 1.6622 / 1.9881 | 1.0328 / 1.3352 |

| Field | docintake P / R / F1 | baseline P / R / F1 | docintake correct |
|---|---|---|---:|
| amount | 0.974 / 0.925 / 0.949 | 0.154 / 0.050 / 0.075 | 37/40 |
| currency | 1.000 / 0.925 / 0.961 | 1.000 / 0.325 / 0.491 | 37/40 |
| date | 1.000 / 0.992 / 0.996 | 0.683 / 0.471 / 0.557 | 118/119 |
| due_date | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 | 19/19 |
| invoice_number | 0.947 / 0.947 / 0.947 | 0.809 / 0.895 / 0.850 | 18/19 |
| order_number | 1.000 / 1.000 / 1.000 | 1.000 / 0.487 / 0.655 | 39/39 |
| tracking_number | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 | 19/19 |
| ticket_id | 1.000 / 1.000 / 1.000 | 1.000 / 0.786 / 0.880 | 14/14 |

Reading the table honestly: the baseline's amount score is near zero because in most templates the first dollar figure is the subtotal, and it only reads `$` amounts, so EUR/GBP documents give it nothing; a first-match extractor is exactly that brittle, which is the point of the comparison, but the size of the gap is a property of this corpus's layout (labelled subtotal/tax/total stacks), not a field measurement. Routing precision 1.000 means no unsafe document was auto-accepted *on this set*; it does not mean every auto-accepted record was field-perfect — one forwarded invoice was auto-accepted with the old invoice number from the forwarded header (below). Coverage 0.717 is the price: 34 of 120 documents go to a human, including some that were actually clean but had a spelled-out amount, a relative date, or a low-confidence classification. The baseline is about 1.6x faster per document; both are around a millisecond, so that gap rarely matters next to the human review it avoids or causes.

docintake's 7 error documents on this set: a forwarded invoice where the old invoice number in the forwarded block won over the new one (auto-accepted — the worst error here); spelled-out amounts on an invoice and a receipt (amount missed, routed to review); a European-decimal amount `1.234,56 EUR` read as `1.23` (routed to review for missing currency); a vague support mail classified `other` (review); a meeting dated "next Tuesday" with no extractable date (review); and a newsletter about invoice processing classified as an invoice (review, since no amount or invoice number followed). Classification confusion is only those last two. Every other error was caught by validation and sent to review rather than auto-accepted wrong.

## What it does

- **Parsing** (`docintake/parse.py`, `docintake/pdf.py`) — `.eml` via stdlib `email`: headers, multipart walk, base64/quoted-printable bodies, HTML-only mail stripped to text, PDF attachments extracted and appended. PDFs via the in-repo extractor: FlateDecode or plain content streams, literal and hex strings, `Tj`/`TJ`, line breaks from `Td`/`T*`. A matching generator (`make_pdf`) writes the same dialect for tests, the demo, and samples, so no binary fixture is committed. Malformed input of any kind degrades to empty/partial text and a review routing; it never raises.
- **Classification** (`docintake/classify.py`) — weighted phrase rules per type (invoice, receipt, support_request, meeting_invite, shipping_notice, other), subject hits counting double, a minimum score and margin before a type is claimed, and the fired rules returned as reasons. "Receipt for invoice INV-1, payment received" lands on receipt, not invoice, because the receipt phrases outweigh the single invoice mention.
- **Extraction** (`docintake/extract.py`) — candidates scored by label context instead of first match: "Total due" beats "Subtotal"/"Tax"/"Cash tendered", amounts after a sign-off are penalised (the credit-limit line in a signature does not become the invoice total), and if only subtotal/tax amounts exist, no total is invented. Dates in ISO, `2 March 2026`, `March 4, 2026`, slash (MDY, or DMY when MDY is impossible) and dot (European DMY) formats, normalised to ISO; due dates picked by their label, the primary date by type-specific labels, and the email `Date` header never used as a meeting/shipping date. Identifiers (invoice/order/tracking/ticket) by label and shape, including spaced tracking numbers; amounts with `$`/`€`/`£` or currency codes, thousands separators, parenthesised negatives; subtotal/tax/shipping/discount captured as their own fields; sender, subject, first email and structured phone. Every field carries confidence, snippet, and span.
- **Validation and routing** (`docintake/validate.py`) — required fields per type, amount sanity (positive, under a ceiling, currency present, confidence floor), total equals subtotal + tax ± shipping/discount when those are present, date sanity and due-after-issue, classification-confidence floor, empty-text check, and duplicate detection by hash of normalised content across a batch. Any issue routes to `needs_review` with the reasons named; otherwise `auto_accept`.
- **CLI** — `python -m docintake intake <file.eml|file.pdf|dir> [...]` prints JSON records (directories are walked, duplicates detected across the batch); `python -m docintake demo` runs a sample invoice email and receipt PDF.

## Failure modes

Named plainly, in rough order of how much they limit real-world use:

1. **No OCR, narrow PDF dialect.** Scanned or image PDFs yield no text and go to review. The extractor also does not handle encrypted PDFs, object streams, custom font encodings/ToUnicode maps, or multi-column layout reconstruction; text from such files is empty or garbled. Real billing PDFs often use exactly those features, so expect a higher review rate (or a real PDF library) in production.
2. **Forwarded/quoted content can win.** Extraction reads the whole body; an old invoice number in a forwarded block beat the new one in the eval set and was auto-accepted. Quote-stripping would help and is not implemented.
3. **English, labelled-layout assumptions.** Classifier phrases, amount labels, and date month names are English. Amounts must be numeric with a currency symbol/code or cents: spelled-out amounts are missed, European decimal commas are misread (`1.234,56` → `1.23`, caught only because the currency then looks missing), and relative dates ("next Tuesday") are not resolved.
4. **Ambiguous dates are guessed.** `03/04/2026` is read as March 4 (MDY) at reduced confidence; a DMY sender's date is silently wrong unless the day makes MDY impossible. Confidence records the ambiguity but routing does not block on it.
5. **Keyword classification cannot read intent.** A newsletter about invoices is an invoice to the rules (validation saved it here by finding no amount); a vague support mail with no ticket/error vocabulary is `other`. New document types need new rules.
6. **Validation checks shape, not truth.** A plausible-but-wrong total that still equals subtotal + tax, or a wrong-but-well-formed tracking number, auto-accepts. The sanity ceiling (1,000,000) is arbitrary and will flag legitimate large invoices.
7. **Eval corpus is synthetic and self-authored.** 120 generated documents written by the same person who wrote the rules; the hard cases are honest but the distribution, layouts, and label wording are invented, and there is no held-out set. Scores compare two implementations on one set, not field performance. Confidence values are hand-set heuristics, not calibrated probabilities.

## Design decisions

- **Stdlib only, Python 3.12.** No dependencies for the library; pytest is the only dev dependency. The PDF extractor/generator pair is deliberately small and its limits are stated rather than hidden behind a dependency.
- **Label-context scoring over first match.** Amounts and dates are chosen by the words around them; that single decision is most of the gap over the baseline, and the baseline is kept in the repo so the claim is reproducible.
- **Review is a first-class outcome.** Routing is conservative on purpose: a missed auto-accept costs a glance, a wrong one costs a wrong payment. Every review decision names its reasons, and coverage is reported next to precision so the trade is visible.
- **Snippets and spans on every field.** A wrong extraction can be debugged from the record alone, and a human reviewer sees exactly which line a value came from.
- **Never crash on input.** Intake faces arbitrary mail; malformed `.eml`/PDF bytes degrade to partial records routed to review.

## How to run

From the repo root, Python 3.12:

```bash
python3 -m docintake demo                       # sample invoice email + receipt PDF as JSON
python3 examples/make_samples.py                # writes examples/sample-invoice.eml + sample-receipt.pdf
python3 -m docintake intake examples/           # intake a directory
python3 benchmarks/run_benchmark.py             # prints the tables above, writes benchmarks/results.json
python3 -m pip install pytest                   # only test dependency
python3 -m pytest                               # 49 tests
```

Library use:

```python
from docintake import intake_bytes, intake_paths

record = intake_bytes(open("invoice.eml", "rb").read(), "invoice.eml")
print(record["doc_type"], record["routing"])
print(record["fields"]["amount"])   # {'value': 1080.0, 'confidence': 0.95, 'snippet': 'Total due: $1,080.00', 'span': [...]}

records = intake_paths(["inbox/"])  # batch, with duplicate detection
```
