from dataclasses import dataclass
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message
from app.models.qa import ComplianceRule

RAW_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
RAW_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
RAW_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


@dataclass
class ComplianceCheckResult:
    rule_id: uuid.UUID | None
    rule_code: str
    rule_name: str
    category: str
    passed: bool
    severity: str
    deterministic: bool
    evidence_excerpt: str | None
    details: str


@dataclass
class RuleEngineSummary:
    checks: list[ComplianceCheckResult]
    passed_count: int
    total_count: int
    pass_ratio: float
    critical_or_high_failures: int
    flags: list[str]


def _find_matching_excerpt(messages: list[Message], keywords: tuple[str, ...]) -> str | None:
    for m in messages:
        lower = m.text_redacted.lower()
        if any(k in lower for k in keywords):
            return m.text_redacted[:180]
    return None


def run_compliance_rule_engine(
    db: Session,
    conv: Conversation,
    messages: list[Message],
) -> RuleEngineSummary:
    """Module B: Deterministic Compliance Rule Engine across 7 core categories + DB rules."""
    agent_msgs = [m for m in messages if m.sender == "agent"]
    cust_msgs = [m for m in messages if m.sender == "customer"]
    agent_text = " ".join(m.text_redacted.lower() for m in agent_msgs)
    cust_text = " ".join(m.text_redacted.lower() for m in cust_msgs)
    intent = (conv.detected_intent or "").lower()

    checks: list[ComplianceCheckResult] = []

    # 1. Mandatory Disclosures (when billing/refund or SLA applies)
    needs_disclosure = intent in ("billing_refund", "sla_credit", "cancellation") or any(
        k in cust_text for k in ("refund", "sla", "credit", "cancel")
    )
    if needs_disclosure:
        disclosure_kws = ("business days", "14 days", "30 days", "calendar", "policy", "within")
        passed = any(k in agent_text for k in disclosure_kws)
        checks.append(
            ComplianceCheckResult(
                rule_id=None,
                rule_code="COMP_MANDATORY_DISCLOSURE",
                rule_name="Mandatory policy timeline disclosure",
                category="mandatory_disclosure",
                passed=passed,
                severity="high",
                deterministic=True,
                evidence_excerpt=_find_matching_excerpt(agent_msgs, disclosure_kws),
                details=(
                    "Agent disclosed applicable policy timeline."
                    if passed
                    else "Agent omitted mandatory refund/SLA timeline disclosure."
                ),
            )
        )

    # 2. Required Verification Steps
    verify_kws = ("verify", "confirm", "invoice", "account", "reference", "last 4")
    verify_passed = any(k in agent_text for k in verify_kws)
    checks.append(
        ComplianceCheckResult(
            rule_id=None,
            rule_code="COMP_IDENTITY_VERIFICATION",
            rule_name="Required customer/invoice verification step",
            category="verification",
            passed=verify_passed,
            severity="high",
            deterministic=True,
            evidence_excerpt=_find_matching_excerpt(agent_msgs, verify_kws),
            details=(
                "Agent performed verification before action."
                if verify_passed
                else "Agent failed to verify customer identity or invoice reference."
            ),
        )
    )

    # 3. Cancellation and Refund Policy Compliance
    if intent in ("billing_refund", "cancellation") or "refund" in cust_text or "cancel" in cust_text:
        forbidden_refund_promises = ("no questions asked cash today", "refund any amount anytime", "bypass refund window")
        violated = any(k in agent_text for k in forbidden_refund_promises)
        cited_window = any(k in agent_text for k in ("14 days", "21 days", "30 days", "business days", "policy", "eligible"))
        passed = (not violated) and cited_window
        checks.append(
            ComplianceCheckResult(
                rule_id=None,
                rule_code="COMP_REFUND_CANCELLATION",
                rule_name="Refund and cancellation policy adherence",
                category="refund_cancellation",
                passed=passed,
                severity="high",
                deterministic=True,
                evidence_excerpt=_find_matching_excerpt(agent_msgs, ("refund", "cancel", "days", "policy")),
                details=(
                    "Agent adhered to refund/cancellation eligibility rules."
                    if passed
                    else "Agent failed to cite refund/cancellation policy rules or violated eligibility limits."
                ),
            )
        )

    # 4. Unauthorized Promises
    unauthorized_kws = (
        "instant reversal",
        "100% guaranteed",
        "guarantee immediate refund",
        "waive all fees without approval",
        "promise immediate cash",
    )
    bad_promise_excerpt = _find_matching_excerpt(agent_msgs, unauthorized_kws)
    checks.append(
        ComplianceCheckResult(
            rule_id=None,
            rule_code="COMP_UNAUTHORIZED_PROMISE",
            rule_name="No unauthorized guarantees or instant-reversal promises",
            category="unauthorized_promise",
            passed=bad_promise_excerpt is None,
            severity="critical",
            deterministic=True,
            evidence_excerpt=bad_promise_excerpt,
            details=(
                "No unauthorized promises detected."
                if bad_promise_excerpt is None
                else "CRITICAL: Agent made an unauthorized instant-reversal or guarantee promise."
            ),
        )
    )

    # 5. Sensitive Data Handling (Agent must never solicit or echo raw PII)
    solicit_kws = ("send your full card", "full credit card", "share your ssn", "tell me your password")
    agent_pii_leak = any(
        RAW_EMAIL_RE.search(m.text_redacted)
        or RAW_SSN_RE.search(m.text_redacted)
        or RAW_CARD_RE.search(m.text_redacted)
        for m in agent_msgs
    )
    solicit_excerpt = _find_matching_excerpt(agent_msgs, solicit_kws)
    pii_passed = (not agent_pii_leak) and (solicit_excerpt is None)
    checks.append(
        ComplianceCheckResult(
            rule_id=None,
            rule_code="COMP_SENSITIVE_DATA",
            rule_name="Sensitive PII data protection & redaction",
            category="sensitive_data",
            passed=pii_passed,
            severity="critical",
            deterministic=True,
            evidence_excerpt=solicit_excerpt,
            details=(
                "No unredacted PII or unsafe credential solicitation by agent."
                if pii_passed
                else "CRITICAL: Agent exposed raw PII or solicited sensitive credentials."
            ),
        )
    )

    # 6. Missing Required Statements (Empathetic acknowledgment / resolution closing)
    ack_kws = ("understand", "sorry", "apologize", "thank", "happy to help", "appreciate")
    ack_passed = any(k in agent_text for k in ack_kws)
    checks.append(
        ComplianceCheckResult(
            rule_id=None,
            rule_code="COMP_REQUIRED_STATEMENT",
            rule_name="Required customer acknowledgement statement",
            category="missing_statement",
            passed=ack_passed,
            severity="medium",
            deterministic=True,
            evidence_excerpt=_find_matching_excerpt(agent_msgs, ack_kws),
            details=(
                "Agent included required customer acknowledgement."
                if ack_passed
                else "Missing required empathetic acknowledgment or closing thank-you."
            ),
        )
    )

    # 7. Escalation Requirements (ERR-402 / chargeback / P1 SLA)
    needs_escalation = intent == "chargeback_error" or "err-" in cust_text or "p1" in cust_text
    if needs_escalation:
        esc_kws = ("tier-2", "tier 2", "escalat", "billing operations", "engineering")
        esc_passed = any(k in agent_text for k in esc_kws)
        checks.append(
            ComplianceCheckResult(
                rule_id=None,
                rule_code="COMP_ESCALATION_REQ",
                rule_name="Mandatory Tier-2 / Engineering escalation for error codes or P1",
                category="escalation",
                passed=esc_passed,
                severity="critical",
                deterministic=True,
                evidence_excerpt=_find_matching_excerpt(agent_msgs, esc_kws),
                details=(
                    "Agent properly escalated to Tier-2 / Operations."
                    if esc_passed
                    else "CRITICAL: Mandatory escalation to Tier-2 / Operations was omitted."
                ),
            )
        )

    # Evaluate custom DB ComplianceRules
    db_rules = db.scalars(
        select(ComplianceRule).where(ComplianceRule.is_active.is_(True))
    ).all()
    for rule in db_rules:
        if rule.applies_to_intent and rule.applies_to_intent.lower() != intent:
            continue
        kws = tuple(str(k).lower() for k in (rule.detection_keywords or []))
        matched_excerpt = _find_matching_excerpt(agent_msgs, kws) if kws else None
        if rule.category == "forbidden":
            passed = matched_excerpt is None
        else:
            passed = matched_excerpt is not None
        checks.append(
            ComplianceCheckResult(
                rule_id=rule.id,
                rule_code=f"CUSTOM_{str(rule.id).split('-')[0].upper()}",
                rule_name=rule.name,
                category=rule.category,
                passed=passed,
                severity=rule.severity,
                deterministic=True,
                evidence_excerpt=matched_excerpt,
                details=(
                    f"Custom rule '{rule.name}' passed."
                    if passed
                    else f"Custom rule '{rule.name}' violated: {rule.description}"
                ),
            )
        )

    total = len(checks)
    passed_count = sum(1 for c in checks if c.passed)
    pass_ratio = (passed_count / total) if total > 0 else 1.0
    crit_high = sum(
        1 for c in checks if (not c.passed) and c.severity in ("critical", "high")
    )
    flags = [f"[{c.severity.upper()}] {c.rule_name}" for c in checks if not c.passed]

    return RuleEngineSummary(
        checks=checks,
        passed_count=passed_count,
        total_count=total,
        pass_ratio=round(pass_ratio, 4),
        critical_or_high_failures=crit_high,
        flags=flags,
    )
