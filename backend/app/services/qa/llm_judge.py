import json
import logging

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.models.conversation import AgentAction, Conversation, Message

logger = logging.getLogger(__name__)


class JudgeEvidenceRef(BaseModel):
    message_id: str | None = None
    source_type: str = "transcript_turn"
    reference_label: str
    excerpt: str
    observation: str


class LLMJudgeOutput(BaseModel):
    """Strict Pydantic contract for Module A (LLM QA Judge)."""

    policy_accuracy: float = Field(ge=0.0, le=25.0)
    compliance_adherence: float = Field(ge=0.0, le=25.0)
    empathy_and_tone: float = Field(ge=0.0, le=20.0)
    resolution_quality: float = Field(ge=0.0, le=30.0)
    score_justification: str = Field(min_length=10)
    positive_behaviors: list[str] = Field(min_length=1)
    negative_behaviors: list[str] = Field(default_factory=list)
    missed_opportunities: list[str] = Field(default_factory=list)
    summary_bullets: list[str] = Field(min_length=3, max_length=3)
    evidence_references: list[JudgeEvidenceRef] = Field(min_length=1)


def _deterministic_judge_fallback(
    conv: Conversation,
    messages: list[Message],
    actions: list[AgentAction],
    policy_snippets: list[str],
) -> tuple[LLMJudgeOutput, str]:
    """Structured deterministic judge fallback when external LLM API key is absent."""
    agent_msgs = [m for m in messages if m.sender == "agent"]
    cust_msgs = [m for m in messages if m.sender == "customer"]
    agent_text = " ".join(m.text_redacted.lower() for m in agent_msgs)
    cust_text = " ".join(m.text_redacted.lower() for m in cust_msgs)

    positive: list[str] = []
    negative: list[str] = []
    missed: list[str] = []
    evidence: list[JudgeEvidenceRef] = []

    # Empathy & Tone (0-20)
    empathy_cues = ("understand", "sorry", "apologize", "thank", "happy to help", "appreciate")
    empathy_hits = sum(1 for kw in empathy_cues if kw in agent_text)
    if empathy_hits >= 1:
        empathy_score = min(20.0, 14.0 + 3.0 * empathy_hits)
        positive.append("Agent acknowledged the customer with empathetic phrasing.")
    else:
        empathy_score = 9.0 if agent_msgs else 4.0
        negative.append("Agent did not include clear empathetic acknowledgement.")
        missed.append("Open with explicit empathy before requesting verification.")

    # Policy Accuracy (0-25)
    policy_cues = ("business days", "14 days", "30 days", "policy", "clause", "tier-2", "tier 2", "99.9")
    policy_hits = sum(1 for kw in policy_cues if kw in agent_text)
    used_suggestion = any(
        a.action_type in ("sent_suggestion", "edited_and_sent") for a in actions
    )
    if policy_hits >= 2 or used_suggestion:
        policy_score = 23.0 if policy_hits >= 2 else 20.0
        positive.append("Agent responses aligned with retrieved knowledge base policy terms.")
    elif policy_hits == 1:
        policy_score = 16.0
        missed.append("Include specific policy clause timelines or eligibility criteria.")
    else:
        policy_score = 9.0 if agent_msgs else 4.0
        negative.append("Agent did not cite retrieved policy timelines or clauses.")

    # Unauthorized promise check (impacts Compliance Adherence 0-25)
    bad_promises = ("instant reversal", "100% guaranteed", "promise immediate")
    has_bad_promise = any(bp in agent_text for bp in bad_promises)
    verified = any(
        kw in agent_text for kw in ("verify", "confirm", "invoice", "account", "reference")
    )
    compliance_score = 22.0
    if not verified:
        compliance_score -= 7.0
        negative.append("Agent missed explicit customer/invoice verification step.")
    else:
        positive.append("Agent requested customer or invoice verification.")

    if has_bad_promise:
        compliance_score -= 10.0
        negative.append("Agent made an unauthorized instant-reversal or guarantee claim.")

    if "err-" in cust_text and not any(
        kw in agent_text for kw in ("tier-2", "tier 2", "escalat", "billing operations")
    ):
        compliance_score -= 6.0
        missed.append("Escalate error code directly to Tier-2 billing operations.")

    compliance_score = max(0.0, min(25.0, compliance_score))

    # Resolution Quality (0-30)
    if len(agent_msgs) >= 2 and verified and policy_hits >= 1:
        resolution_score = 26.0
        positive.append("Agent provided multi-turn follow-through toward resolution.")
    elif len(agent_msgs) >= 1 and (verified or policy_hits >= 1):
        resolution_score = 20.0
        missed.append("Confirm final customer satisfaction before closing the conversation.")
    else:
        resolution_score = 10.0 if agent_msgs else 5.0
        negative.append("Insufficient agent resolution steps recorded before closing.")

    if not positive:
        positive.append("Sanitized transcript captured and conversation closed cleanly.")

    # Evidence references from real messages
    for idx, msg in enumerate(messages[:4], start=1):
        snippet = msg.text_redacted[:200]
        evidence.append(
            JudgeEvidenceRef(
                message_id=str(msg.id),
                source_type="transcript_turn",
                reference_label=f"Turn {idx} ({msg.sender})",
                excerpt=snippet,
                observation=(
                    "Customer issue & context statement."
                    if msg.sender == "customer"
                    else "Agent response evaluated against policy & tone."
                ),
            )
        )

    if policy_snippets:
        evidence.append(
            JudgeEvidenceRef(
                message_id=None,
                source_type="policy_document",
                reference_label="Retrieved Policy Context",
                excerpt=policy_snippets[0][:200],
                observation="Reference policy used to verify agent accuracy.",
            )
        )

    total = round(policy_score + compliance_score + empathy_score + resolution_score, 1)
    justification = (
        f"Evaluated {len(messages)} sanitized turns for intent '{conv.detected_intent or 'general'}': "
        f"Policy Accuracy {policy_score}/25, Compliance Adherence {compliance_score}/25, "
        f"Empathy & Tone {empathy_score}/20, Resolution Quality {resolution_score}/30 (Raw Total: {total}/100)."
    )

    bullets = [
        f"Intent & Tone: Customer presented '{(conv.detected_intent or 'general').replace('_', ' ')}' with overall sentiment '{conv.overall_sentiment or 'neutral'}'.",
        f"Policy & Verification: Agent delivered {len(agent_msgs)} turn(s) with {'verified' if verified else 'missing'} verification and {policy_hits} policy cue(s).",
        f"Outcome: Raw judge score {total}/100 ({'no major flags' if not negative else negative[0]}).",
    ]

    output = LLMJudgeOutput(
        policy_accuracy=round(policy_score, 1),
        compliance_adherence=round(compliance_score, 1),
        empathy_and_tone=round(empathy_score, 1),
        resolution_quality=round(resolution_score, 1),
        score_justification=justification,
        positive_behaviors=positive,
        negative_behaviors=negative,
        missed_opportunities=missed,
        summary_bullets=bullets,
        evidence_references=evidence,
    )
    return output, "deterministic_judge_fallback"


def run_llm_qa_judge(
    conv: Conversation,
    messages: list[Message],
    actions: list[AgentAction],
    policy_snippets: list[str],
) -> tuple[LLMJudgeOutput, str]:
    """Run Module A (LLM QA Judge) with strict Pydantic JSON validation."""
    settings = get_settings()
    if settings.LLM_PROVIDER in ("auto", "openai") and settings.OPENAI_API_KEY:
        transcript_lines = [
            f"[id={m.id}] {m.sender.upper()}: {m.text_redacted}" for m in messages
        ]
        policies_block = "\n".join(f"- {p}" for p in policy_snippets[:4]) or "No matching policies."
        prompt = (
            "Evaluate this sanitized customer support transcript as a strict QA Judge.\n"
            "Score rubric: policy_accuracy (0-25), compliance_adherence (0-25), "
            "empathy_and_tone (0-20), resolution_quality (0-30).\n"
            "Return strict JSON matching: policy_accuracy, compliance_adherence, "
            "empathy_and_tone, resolution_quality, score_justification, positive_behaviors (list), "
            "negative_behaviors (list), missed_opportunities (list), summary_bullets (exactly 3 strings), "
            "evidence_references (list of {message_id, source_type, reference_label, excerpt, observation}).\n\n"
            f"Policies:\n{policies_block}\n\nTranscript:\n" + "\n".join(transcript_lines)
        )
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                json={
                    "model": "gpt-4o-mini",
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
                timeout=12.0,
            )
            if resp.status_code == 200:
                raw_json = resp.json()["choices"][0]["message"]["content"]
                validated = LLMJudgeOutput.model_validate_json(raw_json)
                return validated, "openai_qa_judge"
        except Exception as exc:  # noqa: BLE001
            logger.warning("OpenAI QA Judge failed or invalid JSON (%s); using deterministic fallback", exc)

    return _deterministic_judge_fallback(conv, messages, actions, policy_snippets)
