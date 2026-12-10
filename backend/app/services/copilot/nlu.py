from dataclasses import dataclass
import re
from collections.abc import Iterable

INTENT_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "chargeback_error",
        ("err-", "error code", "chargeback", "settlement hold", "dispute", "gateway error"),
    ),
    (
        "billing_refund",
        ("refund", "charged twice", "duplicate charge", "overcharged", "billing", "invoice", "money back"),
    ),
    (
        "sla_credit",
        ("sla", "downtime", "outage", "uptime", "service credit", "p1", "engineering bridge"),
    ),
    (
        "account_access",
        ("login", "sso", "password", "locked out", "mfa", "certificate", "access"),
    ),
    (
        "cancellation",
        ("cancel", "cancellation", "terminate subscription", "close account", "stop renewal"),
    ),
]

NEGATIVE_STRONG = (
    "unacceptable", "furious", "ridiculous", "scam", "lawsuit", "terrible", "worst", "angry", "fed up"
)
NEGATIVE_MILD = (
    "frustrated", "confused", "charged twice", "again", "waiting", "problem", "issue", "broken", "hold", "error"
)
POSITIVE_CUES = (
    "thank", "thanks", "appreciate", "helpful", "great", "resolved", "awesome", "perfect", "clear"
)


@dataclass
class TurnNLU:
    intent: str
    intent_confidence: float
    sentiment: str
    sentiment_score: float
    escalation_risk: float


def detect_intent_and_sentiment(
    text_redacted: str,
    previous_intent: str | None = None,
) -> TurnNLU:
    """Detect turn-level customer intent, sentiment, numeric score, and escalation risk."""
    lower = text_redacted.lower().strip()

    # Intent matching by keyword density
    best_intent = "general_inquiry"
    best_hits = 0
    for intent_name, keywords in INTENT_RULES:
        hits = sum(1 for kw in keywords if kw in lower)
        if hits > best_hits:
            best_hits = hits
            best_intent = intent_name

    if best_hits == 0:
        if previous_intent and len(lower.split()) <= 8 and any(
            w in lower for w in ("invoice", "yes", "ok", "8821", "number", "account", "confirmed")
        ):
            best_intent = previous_intent
            intent_conf = 0.68
        else:
            intent_conf = 0.45
    else:
        intent_conf = min(0.96, 0.65 + 0.12 * best_hits)

    # Sentiment scoring
    strong_neg = sum(1 for kw in NEGATIVE_STRONG if kw in lower)
    mild_neg = sum(1 for kw in NEGATIVE_MILD if kw in lower)
    pos_hits = sum(1 for kw in POSITIVE_CUES if kw in lower)

    raw_score = (0.35 * pos_hits) - (0.55 * strong_neg) - (0.22 * mild_neg)
    if "!" in text_redacted and strong_neg > 0:
        raw_score -= 0.15
    score = max(-1.0, min(1.0, round(raw_score, 3)))

    if score <= -0.55:
        sentiment = "angry"
    elif score <= -0.2:
        sentiment = "frustrated"
    elif score < 0.0:
        sentiment = "concerned"
    elif score >= 0.25:
        sentiment = "positive"
    else:
        sentiment = "neutral"

    escalation_risk = round(
        max(0.05, min(0.98, 0.20 + (-score * 0.55 if score < 0 else -score * 0.10))),
        3,
    )

    return TurnNLU(
        intent=best_intent,
        intent_confidence=round(intent_conf, 3),
        sentiment=sentiment,
        sentiment_score=score,
        escalation_risk=escalation_risk,
    )


def build_issue_summary(
    customer_messages: Iterable[str],
    detected_intent: str | None,
    overall_sentiment: str | None,
) -> str:
    """Summarize the customer's reported issue strictly from redacted customer turns."""
    msgs = [m.strip() for m in customer_messages if m and m.strip()]
    if not msgs:
        return "Awaiting initial customer message."

    latest = msgs[-1]
    first = msgs[0]
    intent_label = (detected_intent or "general_inquiry").replace("_", " ")
    sentiment_label = overall_sentiment or "neutral"

    if len(msgs) == 1:
        snippet = first if len(first) <= 180 else first[:177] + "..."
        return f"Intent: {intent_label} ({sentiment_label}). Customer stated: \"{snippet}\""

    first_snip = first if len(first) <= 110 else first[:107] + "..."
    latest_snip = latest if len(latest) <= 110 else latest[:107] + "..."
    return (
        f"Intent: {intent_label} ({sentiment_label}). "
        f"Started with: \"{first_snip}\" | Latest update: \"{latest_snip}\""
    )
