"""Rule/scoring document-type classifier with reasons.

Each type has weighted phrase rules. Subject hits count double. The
winner needs a minimum score and a margin over the runner-up, otherwise
the document is `other` (or the winner at low confidence, which routing
sends to review). Reasons name every rule that fired, so a wrong call is
debuggable from the record alone.
"""
from __future__ import annotations

import re

TYPES = ("invoice", "receipt", "support_request", "meeting_invite",
         "shipping_notice", "other")

# (pattern, weight) — weights are hand-set: defining phrases 3, strong
# context 2, weak hints 1.
RULES: dict[str, list[tuple[str, int]]] = {
    "invoice": [
        (r"\binvoice\b", 3), (r"\bamount due\b", 3), (r"\bbalance due\b", 3),
        (r"\bdue date\b", 2), (r"\bpayment terms\b", 2), (r"\bbill(?:ed)? to\b", 2),
        (r"\bremittance\b", 2), (r"\bsubtotal\b", 1), (r"\bnet (?:15|30|45|60)\b", 2),
        (r"\bplease pay\b", 2), (r"\bpayable\b", 1),
    ],
    "receipt": [
        (r"\breceipt\b", 3), (r"\bpayment received\b", 3),
        (r"\bthank you for your (?:purchase|order|payment)\b", 3),
        (r"\bpaid\b", 2), (r"\bcard ending\b", 2), (r"\bchange due\b", 2),
        (r"\bcash tendered\b", 2), (r"\btransaction (?:id|number)\b", 1),
    ],
    "support_request": [
        (r"\bsupport (?:request|ticket)\b", 3), (r"\bticket\b", 2),
        (r"\bissue\b", 1), (r"\berror\b", 1), (r"\bnot working\b", 2),
        (r"\bcan(?:not|'t) (?:log ?in|access|open)\b", 3),
        (r"\bhelp (?:me|with|desk)\b", 1), (r"\bbug\b", 2),
        (r"\bplease (?:fix|resolve|advise)\b", 2), (r"\bcrash(?:es|ed|ing)?\b", 2),
    ],
    "meeting_invite": [
        (r"\bmeeting\b", 2), (r"\binvit(?:e|ation)\b", 2), (r"\bagenda\b", 2),
        (r"\brsvp\b", 3), (r"\bjoin (?:the|us|via)\b", 1),
        (r"\battendees\b", 2), (r"\bcalendar\b", 1),
        (r"\b(?:zoom|teams|meet) (?:link|call)\b", 2),
        (r"\bscheduled for\b", 1), (r"\bcall (?:on|at)\b", 1),
    ],
    "shipping_notice": [
        (r"\btracking\b", 3), (r"\bshipped\b", 3), (r"\bdispatched\b", 3),
        (r"\bout for delivery\b", 3), (r"\bcarrier\b", 2),
        (r"\bpackage\b", 1), (r"\bdelivery estimate\b", 2),
        (r"\bhas been delivered\b", 2), (r"\bshipment\b", 2),
    ],
}
_COMPILED = {t: [(re.compile(p, re.IGNORECASE), w) for p, w in rules]
             for t, rules in RULES.items()}


def classify(subject: str, text: str) -> dict:
    scores: dict[str, int] = {}
    reasons: dict[str, list[str]] = {}
    for dtype, rules in _COMPILED.items():
        score, hits = 0, []
        for pattern, weight in rules:
            in_subject = bool(pattern.search(subject))
            in_body = bool(pattern.search(text))
            if in_subject or in_body:
                gained = weight * (2 if in_subject else 1)
                score += gained
                hits.append(f"{pattern.pattern.replace(chr(92)+'b', '')} (+{gained})")
        scores[dtype] = score
        reasons[dtype] = hits
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best_type, best = ranked[0]
    runner = ranked[1][1]
    if best < 3:
        return {"doc_type": "other", "confidence": 0.4 if best == 0 else 0.35,
                "scores": scores, "reasons": [f"no type reached score 3 (best {best_type}={best})"]}
    margin = best - runner
    confidence = min(0.97, 0.55 + 0.06 * best + 0.05 * margin)
    if margin == 0:
        confidence = min(confidence, 0.5)
    return {"doc_type": best_type, "confidence": round(confidence, 3),
            "scores": scores, "reasons": reasons[best_type]}
