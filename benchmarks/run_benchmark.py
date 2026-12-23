"""Run both arms over the 120-document corpus, write results.json.

Field scoring: for each field, precision = correct / predicted-present,
recall (exact-match accuracy) = correct / truth-present, F1 harmonic.
Routing precision = auto-accepted documents that were truly clean /
all auto-accepted; coverage = auto-accepted / all. Latency is CPU time
per document (time.process_time), 20 repeats after warmup.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from corpus import build_corpus  # noqa: E402
from docintake import intake_bytes  # noqa: E402
from docintake.baseline import baseline_intake  # noqa: E402

FIELDS = ["amount", "currency", "date", "due_date", "invoice_number",
          "order_number", "tracking_number", "ticket_id"]


def run_arm(corpus, arm: str) -> list[dict]:
    if arm == "docintake":
        seen: dict[str, str] = {}
        return [intake_bytes(c["data"], c["name"], seen) for c in corpus]
    return [baseline_intake(c["data"], c["name"]) for c in corpus]


def score(corpus, records) -> dict:
    correct_type = sum(r["doc_type"] == c["truth"]["doc_type"]
                       for c, r in zip(corpus, records))
    confusion = Counter(f"{c['truth']['doc_type']}->{r['doc_type']}"
                        for c, r in zip(corpus, records)
                        if c["truth"]["doc_type"] != r["doc_type"])
    fields = {}
    for name in FIELDS:
        truth_present = predicted = correct = 0
        for c, r in zip(corpus, records):
            truth = c["truth"].get(name)
            pred = r["fields"].get(name, {}).get("value")
            if truth is not None:
                truth_present += 1
            if pred is not None:
                predicted += 1
            if truth is not None and pred is not None and pred == truth:
                correct += 1
        precision = correct / predicted if predicted else 0.0
        recall = correct / truth_present if truth_present else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        fields[name] = {"truth_present": truth_present, "predicted": predicted,
                        "correct": correct, "precision": round(precision, 4),
                        "recall": round(recall, 4), "f1": round(f1, 4)}
    auto = [(c, r) for c, r in zip(corpus, records) if r["routing"] == "auto_accept"]
    auto_clean = sum(1 for c, _ in auto if c["truth"]["clean"])
    routing = {
        "auto_accepted": len(auto),
        "auto_accept_clean": auto_clean,
        "precision": round(auto_clean / len(auto), 4) if auto else 0.0,
        "coverage": round(len(auto) / len(corpus), 4),
        "needs_review": len(corpus) - len(auto),
    }
    errors = []
    for c, r in zip(corpus, records):
        problems = []
        if r["doc_type"] != c["truth"]["doc_type"]:
            problems.append(f"type {r['doc_type']} != {c['truth']['doc_type']}")
        for name in FIELDS:
            truth = c["truth"].get(name)
            pred = r["fields"].get(name, {}).get("value")
            if truth is not None and pred != truth:
                problems.append(f"{name} {pred!r} != {truth!r}")
        if r["routing"] == "auto_accept" and not c["truth"]["clean"]:
            problems.append("auto-accepted an unclean document")
        if problems:
            errors.append({"case": c["name"], "problems": problems,
                           "routing": r["routing"], "issues": r.get("issues", [])})
    return {"classification_accuracy": round(correct_type / len(corpus), 4),
            "classification_correct": correct_type,
            "confusion": dict(sorted(confusion.items())),
            "fields": fields, "routing": routing, "errors": errors}


def latency(corpus, arm: str, repeats: int = 20) -> dict:
    run_arm(corpus, arm)  # warmup
    per_doc_ms = []
    for _ in range(repeats):
        start = time.process_time()
        run_arm(corpus, arm)
        per_doc_ms.append((time.process_time() - start) * 1000 / len(corpus))
    return {"mean_ms_per_doc": round(statistics.mean(per_doc_ms), 4),
            "p95_ms_per_doc": round(sorted(per_doc_ms)[int(0.95 * repeats) - 1], 4)}


def main() -> None:
    corpus = build_corpus()
    results = {"corpus_size": len(corpus),
               "corpus": "120 generated labelled documents, 20 per type "
                         "(benchmarks/corpus.py); synthetic, self-authored",
               "arms": {}}
    for arm in ("docintake", "baseline"):
        records = run_arm(corpus, arm)
        results["arms"][arm] = {**score(corpus, records),
                                "latency": latency(corpus, arm)}
    out = Path(__file__).parent / "results.json"
    out.write_text(json.dumps(results, indent=2) + "\n")
    for arm, r in results["arms"].items():
        print(f"{arm}: classification {r['classification_correct']}/120 "
              f"({r['classification_accuracy']:.3f}), routing precision "
              f"{r['routing']['precision']:.3f} at coverage "
              f"{r['routing']['coverage']:.3f}, "
              f"{r['latency']['mean_ms_per_doc']} ms/doc")
        for name in FIELDS:
            f = r["fields"][name]
            print(f"  {name:18s} P {f['precision']:.3f} R {f['recall']:.3f} "
                  f"F1 {f['f1']:.3f} ({f['correct']}/{f['truth_present']})")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
