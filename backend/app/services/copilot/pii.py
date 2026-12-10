from dataclasses import dataclass
import re

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)"
)
SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z_-]{20,})\b")


@dataclass
class RedactionResult:
    text_redacted: str
    redacted_entities: list[str]
    was_redacted: bool


def redact_pii(raw_text: str) -> RedactionResult:
    """Redact sensitive PII from raw text prior to AI processing and database storage."""
    text_out = raw_text
    entities: list[str] = []

    if SECRET_RE.search(text_out):
        text_out = SECRET_RE.sub("[REDACTED_SECRET]", text_out)
        entities.append("api_secret")

    if SSN_RE.search(text_out):
        text_out = SSN_RE.sub("[REDACTED_SSN]", text_out)
        entities.append("ssn")

    def _replace_card(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19:
            entities.append("payment_card")
            return f"[REDACTED_CARD_LAST4:{digits[-4:]}]"
        return match.group(0)

    text_out = CARD_RE.sub(_replace_card, text_out)

    if EMAIL_RE.search(text_out):
        text_out = EMAIL_RE.sub("[REDACTED_EMAIL]", text_out)
        entities.append("email")

    if PHONE_RE.search(text_out):
        text_out = PHONE_RE.sub("[REDACTED_PHONE]", text_out)
        entities.append("phone")

    unique_entities = sorted(set(entities))
    return RedactionResult(
        text_redacted=text_out,
        redacted_entities=unique_entities,
        was_redacted=len(unique_entities) > 0,
    )
