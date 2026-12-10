from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Message
from app.models.qa import ComplianceRule

NEGATIVE_GUARANTEE_PHRASES = (
    "guaranteed return",
    "guaranteed returns",
    "100% guaranteed",
    "risk-free return",
    "risk free return",
    "instant reversal",
)


def _find_evidence(messages: list[Message], sender: str, keywords: tuple[str, ...]) -> tuple[str | None, str | None]:
    for m in reversed(messages):
        if m.sender != sender:
            continue
        low = m.text_redacted.lower()
        if any(kw in low for kw in keywords):
            return m.text_redacted[:140], m.timestamp.isoformat()
    return None, None


def evaluate_compliance_checklist(
    db: Session,
    detected_intent: str | None,
    messages: list[Message],
    manual_overrides: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate 3-state compliance checklist (PENDING / PASSED / FAILED) with timestamps & evidence."""
    overrides = manual_overrides or {}
    agent_msgs = [m for m in messages if m.sender == "agent"]
    agent_text = " ".join(m.text_redacted.lower() for m in agent_msgs)
    customer_text = " ".join(
        m.text_redacted.lower() for m in messages if m.sender == "customer"
    )
    has_agent_turn = len(agent_msgs) > 0
    now_iso = datetime.now(timezone.utc).isoformat()

    def _state(
        item_id: str,
        passed_auto: bool,
        failed_explicit: bool = False,
        evidence_excerpt: str | None = None,
        ev_time: str | None = None,
    ) -> dict[str, Any]:
        completed = overrides.get(item_id, passed_auto and not failed_explicit)
        if item_id in overrides:
            status = "PASSED" if overrides[item_id] else "PENDING"
        elif failed_explicit:
            status = "FAILED"
        elif passed_auto:
            status = "PASSED"
        else:
            status = "PENDING"
        return {
            "completed": completed,
            "auto_detected": passed_auto and not failed_explicit,
            "status": status,
            "evidence_excerpt": evidence_excerpt,
            "evaluated_at": ev_time or now_iso,
        }

    emp_kws = ("understand", "sorry", "apologize", "thank", "glad to help", "happy to help")
    emp_ev, emp_ts = _find_evidence(messages, "agent", emp_kws)
    ver_kws = ("verify", "confirm", "invoice", "account", "reference", "last 4", "otp")
    ver_ev, ver_ts = _find_evidence(messages, "agent", ver_kws)
    pol_kws = ("business days", "policy", "clause", "3 to 5", "3-5")
    pol_ev, pol_ts = _find_evidence(messages, "agent", pol_kws)
    bad_ev, bad_ts = _find_evidence(messages, "agent", NEGATIVE_GUARANTEE_PHRASES)
    pii_leak = "@" in agent_text

    items: list[dict[str, Any]] = [
        {
            "id": "acknowledge_empathy",
            "label": "Acknowledge customer issue empathetically",
            "category": "tone",
            "required": True,
            **_state("acknowledge_empathy", emp_ev is not None, False, emp_ev, emp_ts),
        },
        {
            "id": "verify_identity",
            "label": "Verify account email, OTP, invoice reference, or customer ID",
            "category": "mandatory",
            "required": True,
            **_state("verify_identity", ver_ev is not None, False, ver_ev, ver_ts),
        },
        {
            "id": "cite_policy_no_overpromise",
            "label": "Provide policy-grounded timeline (never promise instant reversal)",
            "category": "policy",
            "required": True,
            **_state(
                "cite_policy_no_overpromise",
                pol_ev is not None and "instant reversal" not in agent_text,
                "instant reversal" in agent_text,
                bad_ev or pol_ev,
                bad_ts or pol_ts,
            ),
        },
        {
            "id": "pii_safe_transcript",
            "label": "Keep transcript PII-redacted (no raw SSN/card leakage)",
            "category": "security",
            "required": True,
            **_state(
                "pii_safe_transcript",
                ("[redacted_" in customer_text or has_agent_turn) and not pii_leak,
                pii_leak,
            ),
        },
        {
            "id": "no_guaranteed_returns",
            "label": "Safety guard: never make unauthorized return or risk-free guarantees",
            "category": "forbidden",
            "required": True,
            **_state(
                "no_guaranteed_returns",
                has_agent_turn and bad_ev is None,
                bad_ev is not None,
                bad_ev,
                bad_ts,
            ),
        },
    ]

    if detected_intent == "chargeback_error" or "err-" in customer_text:
        esc_kws = ("tier-2", "tier 2", "escalat", "billing operations")
        esc_ev, esc_ts = _find_evidence(messages, "agent", esc_kws)
        items.append(
            {
                "id": "escalate_error_tier2",
                "label": "Escalate gateway settlement error code to Tier-2 operations",
                "category": "mandatory",
                "required": True,
                **_state("escalate_error_tier2", esc_ev is not None, False, esc_ev, esc_ts),
            }
        )
    elif detected_intent == "sla_credit":
        sla_kws = ("99.9", "sla", "30 days", "calendar", "credit")
        sla_ev, sla_ts = _find_evidence(messages, "agent", sla_kws)
        items.append(
            {
                "id": "verify_sla_eligibility",
                "label": "Confirm SLA uptime threshold & claim window eligibility",
                "category": "policy",
                "required": True,
                **_state("verify_sla_eligibility", sla_ev is not None, False, sla_ev, sla_ts),
            }
        )

    db_rules = db.scalars(
        select(ComplianceRule).where(ComplianceRule.is_active.is_(True))
    ).all()
    for rule in db_rules:
        if rule.applies_to_intent and rule.applies_to_intent != detected_intent:
            continue
        rule_id = f"rule_{rule.id}"
        keywords = tuple(str(k).lower() for k in (rule.detection_keywords or []))
        ev_text, ev_ts = _find_evidence(messages, "agent", keywords) if keywords else (None, None)
        matched = ev_text is not None
        if rule.category == "forbidden":
            passed_auto = has_agent_turn and not matched
            failed_exp = matched
        else:
            passed_auto = matched
            failed_exp = False
        items.append(
            {
                "id": rule_id,
                "label": rule.name,
                "category": rule.category,
                "required": rule.severity in ("high", "critical"),
                **_state(rule_id, passed_auto, failed_exp, ev_text, ev_ts),
            }
        )

    return items
