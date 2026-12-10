from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.conversation import AgentAction, Conversation, Message
from app.models.knowledge import PreloadedQA
from app.models.qa import QAEvaluation
from app.models.user import User
from app.services.copilot.checklist import evaluate_compliance_checklist
from app.services.copilot.llm_adapter import (
    generate_grounded_suggestions,
    generate_hybrid_rag_answer,
)
from app.services.copilot.nlu import build_issue_summary, detect_intent_and_sentiment
from app.services.copilot.pii import redact_pii
from app.services.qa.pipeline import enqueue_qa_evaluation
from app.services.rag.retrieval import query_knowledge_base
from app.services.rag.service import save_unique_gemini_qa_candidate


def record_agent_action(
    db: Session,
    conversation_id: uuid.UUID,
    agent_id: uuid.UUID | None,
    action_type: str,
    payload: dict[str, Any] | None = None,
) -> AgentAction:
    action = AgentAction(
        conversation_id=conversation_id,
        agent_id=agent_id,
        action_type=action_type,
        payload_json=payload or {},
    )
    db.add(action)
    db.flush()
    return action


def _load_messages(db: Session, conversation_id: uuid.UUID) -> list[Message]:
    return list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.timestamp.asc())
        ).all()
    )


def _load_actions(db: Session, conversation_id: uuid.UUID) -> list[AgentAction]:
    return list(
        db.scalars(
            select(AgentAction)
            .where(AgentAction.conversation_id == conversation_id)
            .order_by(AgentAction.created_at.desc())
            .limit(30)
        ).all()
    )


def build_copilot_state(db: Session, conv: Conversation) -> dict[str, Any]:
    messages = _load_messages(db, conv.id)
    meta = dict(conv.metadata_json or {})
    overrides = dict(meta.get("checklist_overrides") or {})
    checklist = evaluate_compliance_checklist(
        db=db,
        detected_intent=conv.detected_intent,
        messages=messages,
        manual_overrides=overrides,
    )

    latest_copilot: dict[str, Any] | None = None
    for msg in reversed(messages):
        if msg.sender == "customer" and msg.copilot_payload:
            latest_copilot = msg.copilot_payload
            break

    trajectory = list(meta.get("sentiment_trajectory") or [])
    issue_summary = meta.get("issue_summary") or build_issue_summary(
        [m.text_redacted for m in messages if m.sender == "customer"],
        conv.detected_intent,
        conv.overall_sentiment,
    )

    failed_items = [c for c in checklist if c.get("status") == "FAILED"]
    effective_risk = 1.0 if failed_items else conv.escalation_risk

    return {
        "detected_intent": conv.detected_intent,
        "overall_sentiment": conv.overall_sentiment,
        "escalation_risk": effective_risk,
        "issue_summary": issue_summary,
        "sentiment_trajectory": trajectory,
        "compliance_checklist": checklist,
        "latest_copilot": latest_copilot,
        "speech_analytics": meta.get("speech_analytics"),
        "crm_prefill": meta.get("crm_prefill"),
        "auto_reply_enabled": bool(meta.get("auto_reply_enabled", True)),
    }


def serialize_snapshot(db: Session, conv: Conversation) -> dict[str, Any]:
    messages = _load_messages(db, conv.id)
    actions = _load_actions(db, conv.id)
    copilot_state = build_copilot_state(db, conv)
    agent_name = None
    if conv.agent_id:
        agent = db.get(User, conv.agent_id)
        agent_name = agent.name if agent else None

    duration: int | None = None
    if conv.ended_at and conv.started_at:
        duration = max(0, int((conv.ended_at - conv.started_at).total_seconds()))

    latest_eval = db.scalar(
        select(QAEvaluation)
        .where(QAEvaluation.conversation_id == conv.id)
        .order_by(QAEvaluation.evaluation_version.desc())
    )

    return {
        "conversation": {
            "id": str(conv.id),
            "customer_id": conv.customer_id,
            "customer_name": conv.customer_name,
            "customer_tier": conv.customer_tier,
            "agent_id": str(conv.agent_id) if conv.agent_id else None,
            "agent_name": agent_name,
            "channel": conv.channel,
            "status": conv.status,
            "detected_intent": conv.detected_intent,
            "overall_sentiment": conv.overall_sentiment,
            "escalation_risk": conv.escalation_risk,
            "duration_seconds": duration,
            "started_at": conv.started_at.isoformat(),
            "ended_at": conv.ended_at.isoformat() if conv.ended_at else None,
        },
        "qa_evaluation": (
            {
                "id": str(latest_eval.id),
                "evaluation_version": latest_eval.evaluation_version,
                "evaluation_status": latest_eval.evaluation_status,
                "overall_score": latest_eval.overall_score,
                "risk_level": latest_eval.risk_level,
                "human_review_status": latest_eval.human_review_status,
            }
            if latest_eval
            else None
        ),
        "messages": [
            {
                "id": str(m.id),
                "conversation_id": str(m.conversation_id),
                "sender": m.sender,
                "text_redacted": m.text_redacted,
                "intent": m.intent,
                "sentiment": m.sentiment,
                "sentiment_score": m.sentiment_score,
                "copilot_payload": m.copilot_payload,
                "timestamp": m.timestamp.isoformat(),
            }
            for m in messages
        ],
        "copilot": copilot_state,
        "actions": [
            {
                "id": str(a.id),
                "action_type": a.action_type,
                "payload_json": a.payload_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ],
    }


TRIVIAL_ACK_PHRASES = {
    "hi", "hello", "hey", "ok", "okay", "k", "thanks", "thank you",
    "got it", "understood", "sounds good", "alright", "bye", "goodbye",
    "sure", "yes", "no", "cool", "great",
}


def _is_trivial_acknowledgment(text: str) -> bool:
    cleaned = " ".join(text.lower().strip(" .!?,:;").split())
    if not cleaned:
        return True
    if cleaned in TRIVIAL_ACK_PHRASES:
        return True
    words = cleaned.split()
    return len(words) <= 2 and len(cleaned) <= 14 and not any(ch.isdigit() for ch in cleaned)


def process_customer_message(
    db: Session,
    conv: Conversation,
    raw_content: str,
    confidence_threshold: float = 0.36,
) -> dict[str, Any]:
    if conv.status != "active":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot send messages while conversation is '{conv.status}'. Resume conversation first.",
        )

    redaction = redact_pii(raw_content)
    nlu = detect_intent_and_sentiment(
        redaction.text_redacted, previous_intent=conv.detected_intent
    )

    if _is_trivial_acknowledgment(redaction.text_redacted):
        copilot_payload: dict[str, Any] = {
            "intent": nlu.intent,
            "intent_confidence": nlu.intent_confidence,
            "sentiment": nlu.sentiment,
            "sentiment_score": nlu.sentiment_score,
            "escalation_risk": nlu.escalation_risk,
            "pii_redacted": redaction.was_redacted,
            "redacted_entities": redaction.redacted_entities,
            "ai_skipped": True,
            "ai_skipped_reason": "trivial_acknowledgment",
            "rag_supported": False,
            "answer_suppressed": False,
            "suppression_reason": None,
            "retrieval_confidence": 0.0,
            "confidence_threshold": confidence_threshold,
            "embedding_provider": "skipped_trivial_turn",
            "suggestion_provider": "skipped_trivial_turn",
            "knowledge_gap_logged": False,
            "knowledge_gap_id": None,
            "conflict_detected": False,
            "conflicts": [],
            "citations": [],
            "suggestions": [],
        }
    else:
        prior_msgs = _load_messages(db, conv.id)
        normalized_current = " ".join(redaction.text_redacted.lower().split())
        reused_payload: dict[str, Any] | None = None
        for pm in reversed(prior_msgs):
            if (
                pm.sender == "customer"
                and pm.copilot_payload
                and not pm.copilot_payload.get("ai_skipped")
                and " ".join(pm.text_redacted.lower().split()) == normalized_current
            ):
                reused_payload = dict(pm.copilot_payload)
                reused_payload["ai_cached_turn"] = True
                break

        if reused_payload is not None:
            copilot_payload = reused_payload
        else:
            rag_result = query_knowledge_base(
                db=db,
                query=redaction.text_redacted,
                top_k=4,
                confidence_threshold=confidence_threshold,
                log_gaps=True,
                conversation_id=conv.id,
            )

            suggestions_res = generate_grounded_suggestions(
                customer_message_redacted=redaction.text_redacted,
                rag_result=rag_result,
                sentiment=nlu.sentiment,
            )

            copilot_payload = {
                "intent": nlu.intent,
                "intent_confidence": nlu.intent_confidence,
                "sentiment": nlu.sentiment,
                "sentiment_score": nlu.sentiment_score,
                "escalation_risk": nlu.escalation_risk,
                "pii_redacted": redaction.was_redacted,
                "redacted_entities": redaction.redacted_entities,
                "rag_supported": rag_result.supported,
                "answer_suppressed": suggestions_res.suppressed,
                "suppression_reason": suggestions_res.suppression_reason,
                "retrieval_confidence": rag_result.confidence,
                "confidence_threshold": rag_result.confidence_threshold,
                "embedding_provider": rag_result.embedding_provider,
                "suggestion_provider": suggestions_res.provider_mode,
                "match_tier": rag_result.match_tier,
                "best_preloaded_score": rag_result.best_preloaded_score,
                "preloaded_matches": [
                    {
                        "id": str(m.id),
                        "question": m.question,
                        "answer": m.answer,
                        "category": m.category,
                        "source": m.source,
                        "rerank_score": m.rerank_score,
                    }
                    for m in rag_result.preloaded_matches
                ],
                "knowledge_gap_logged": rag_result.knowledge_gap_logged,
                "knowledge_gap_id": (
                    str(rag_result.knowledge_gap_id) if rag_result.knowledge_gap_id else None
                ),
                "conflict_detected": rag_result.conflict_detected,
                "conflicts": [
                    {
                        "document_a_title": c.document_a_title,
                        "document_b_title": c.document_b_title,
                        "reason": c.reason,
                    }
                    for c in rag_result.conflicts
                ],
                "citations": [
                    {
                        "chunk_id": str(cit.chunk_id),
                        "document_id": str(cit.document_id),
                        "doc_title": cit.doc_title,
                        "category": cit.category,
                        "version": cit.version,
                        "section_title": cit.section_title,
                        "clause_id": cit.clause_id,
                        "page_number": cit.page_number,
                        "snippet": cit.content,
                        "rerank_score": cit.rerank_score,
                        "vector_score": cit.vector_score,
                        "bm25_score": cit.bm25_score,
                    }
                    for cit in rag_result.citations
                ],
                "suggestions": [
                    {
                        "id": s.id,
                        "title": s.title,
                        "reply_text": s.reply_text,
                        "tone": s.tone,
                        "source_doc_title": s.source_doc_title,
                        "source_reference": s.source_reference,
                    }
                    for s in suggestions_res.suggestions
                ],
            }

    msg = Message(
        conversation_id=conv.id,
        sender="customer",
        text_redacted=redaction.text_redacted,
        intent=nlu.intent,
        sentiment=nlu.sentiment,
        sentiment_score=nlu.sentiment_score,
        copilot_payload=copilot_payload,
    )
    db.add(msg)
    db.flush()

    # Update conversation rolling NLU metadata & trajectory
    conv.detected_intent = nlu.intent
    conv.overall_sentiment = nlu.sentiment
    conv.escalation_risk = nlu.escalation_risk

    all_msgs = _load_messages(db, conv.id)
    meta = dict(conv.metadata_json or {})
    trajectory = list(meta.get("sentiment_trajectory") or [])
    trajectory.append(
        {
            "turn": len(trajectory) + 1,
            "sender": "customer",
            "sentiment": nlu.sentiment,
            "score": nlu.sentiment_score,
            "intent": nlu.intent,
            "timestamp": msg.timestamp.isoformat(),
        }
    )
    meta["sentiment_trajectory"] = trajectory
    meta["issue_summary"] = build_issue_summary(
        [m.text_redacted for m in all_msgs if m.sender == "customer"],
        conv.detected_intent,
        conv.overall_sentiment,
    )
    conv.metadata_json = meta

    db.commit()
    db.refresh(conv)
    return serialize_snapshot(db, conv)


def process_agent_message(
    db: Session,
    conv: Conversation,
    agent_user: User,
    raw_content: str,
    action_type: str = "sent_manual_reply",
    suggestion_id: str | None = None,
) -> dict[str, Any]:
    if conv.status != "active":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot send messages while conversation is '{conv.status}'. Resume conversation first.",
        )

    redaction = redact_pii(raw_content)
    msg = Message(
        conversation_id=conv.id,
        sender="agent",
        text_redacted=redaction.text_redacted,
        intent=conv.detected_intent,
        sentiment="neutral",
        sentiment_score=0.2,
    )
    db.add(msg)
    db.flush()

    record_agent_action(
        db=db,
        conversation_id=conv.id,
        agent_id=agent_user.id,
        action_type=action_type,
        payload={
            "message_id": str(msg.id),
            "suggestion_id": suggestion_id,
            "pii_redacted": redaction.was_redacted,
        },
    )

    db.commit()
    db.refresh(conv)
    return serialize_snapshot(db, conv)


GREETING_TRIGGERS = {"hi", "hello", "hey"}


def should_schedule_auto_reply_for_snapshot(snapshot: dict[str, Any]) -> bool:
    """Return True if the latest message in snapshot is a customer turn eligible for 10s auto-reply."""
    conv_meta = snapshot.get("conversation") or {}
    copilot_meta = snapshot.get("copilot") or {}
    if conv_meta.get("status") != "active":
        return False
    if not copilot_meta.get("auto_reply_enabled", True):
        return False
    messages = snapshot.get("messages") or []
    if not messages:
        return False
    last_msg = messages[-1]
    if last_msg.get("sender") != "customer":
        return False
    payload = last_msg.get("copilot_payload") or {}
    if payload.get("ai_skipped"):
        cleaned = " ".join(str(last_msg.get("text_redacted") or "").lower().strip(" .!?,:;").split())
        return cleaned in GREETING_TRIGGERS
    return True


def process_ai_auto_reply(
    db: Session,
    conversation_id: uuid.UUID,
    trigger_message_id: uuid.UUID,
) -> dict[str, Any] | None:
    """Send a Hybrid RAG + Gemini auto-reply if the conversation is active and no agent replied."""
    settings = get_settings()
    if not settings.AUTO_REPLY_ENABLED:
        return None

    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.status != "active":
        return None

    meta = dict(conv.metadata_json or {})
    if not bool(meta.get("auto_reply_enabled", True)):
        return None

    messages = _load_messages(db, conv.id)
    if not messages:
        return None

    last_msg = messages[-1]
    if last_msg.sender != "customer" or last_msg.id != trigger_message_id:
        return None

    payload = dict(last_msg.copilot_payload or {})
    threshold = float(payload.get("confidence_threshold") or 0.36)
    rag_result = query_knowledge_base(
        db=db,
        query=last_msg.text_redacted,
        top_k=4,
        confidence_threshold=threshold,
        log_gaps=False,
        conversation_id=conv.id,
    )

    recent_history = [(m.sender, m.text_redacted) for m in messages[:-1]]
    hybrid_res = generate_hybrid_rag_answer(
        query=last_msg.text_redacted,
        rag_result=rag_result,
        customer_name=conv.customer_name,
        customer_tier=conv.customer_tier,
        intent=conv.detected_intent,
        sentiment=conv.overall_sentiment,
        recent_history=recent_history,
        allow_unique_gemini=True,
        guaranteed_fallback=settings.AUTO_REPLY_GUARANTEED_FALLBACK,
    )

    if not hybrid_res.text:
        return None

    if hybrid_res.used_preloaded_qa_id is not None:
        qa_row = db.get(PreloadedQA, hybrid_res.used_preloaded_qa_id)
        if qa_row is not None:
            qa_row.usage_count = (qa_row.usage_count or 0) + 1

    if hybrid_res.is_unique_generated and settings.HYBRID_RAG_SAVE_UNIQUE_CANDIDATES:
        save_unique_gemini_qa_candidate(
            db=db,
            question=last_msg.text_redacted,
            answer=hybrid_res.text,
            category=conv.detected_intent or "general",
        )

    redaction = redact_pii(hybrid_res.text)
    msg = Message(
        conversation_id=conv.id,
        sender="agent",
        text_redacted=redaction.text_redacted,
        intent=conv.detected_intent,
        sentiment="neutral",
        sentiment_score=0.2,
        copilot_payload={
            "auto_generated": True,
            "provider": hybrid_res.provider,
            "match_tier": hybrid_res.match_tier,
            "used_preloaded_qa_id": (
                str(hybrid_res.used_preloaded_qa_id)
                if hybrid_res.used_preloaded_qa_id
                else None
            ),
            "fallback_reason": hybrid_res.fallback_reason,
            "model": (
                settings.GEMINI_MODEL
                if hybrid_res.provider.startswith("gemini")
                else None
            ),
            "trigger_message_id": str(trigger_message_id),
            "delay_seconds": settings.AUTO_REPLY_DELAY_SECONDS,
        },
    )
    db.add(msg)
    db.flush()

    record_agent_action(
        db=db,
        conversation_id=conv.id,
        agent_id=conv.agent_id,
        action_type="ai_auto_reply_10s",
        payload={
            "message_id": str(msg.id),
            "trigger_message_id": str(trigger_message_id),
            "provider": hybrid_res.provider,
            "match_tier": hybrid_res.match_tier,
            "fallback_reason": hybrid_res.fallback_reason,
            "pii_redacted": redaction.was_redacted,
        },
    )

    db.commit()
    db.refresh(conv)
    return serialize_snapshot(db, conv)


def transition_conversation_status(
    db: Session,
    conv: Conversation,
    actor: User,
    target_status: str,
) -> dict[str, Any]:
    if target_status == "paused":
        if conv.status == "closed":
            raise HTTPException(status_code=409, detail="Closed conversations cannot be paused.")
        conv.status = "paused"
        action_name = "conversation_paused"
    elif target_status == "active":
        if conv.status == "closed":
            conv.ended_at = None
        conv.status = "active"
        action_name = "conversation_resumed"
    elif target_status == "closed":
        conv.status = "closed"
        conv.ended_at = datetime.now(timezone.utc)
        action_name = "conversation_closed"
        state_now = build_copilot_state(db, conv)
        checklist_now = state_now.get("compliance_checklist") or []
        passed_cnt = sum(1 for c in checklist_now if c.get("status") == "PASSED" or c.get("completed"))
        failed_cnt = sum(1 for c in checklist_now if c.get("status") == "FAILED")
        analytics = state_now.get("speech_analytics") or {}
        meta = dict(conv.metadata_json or {})
        meta["crm_prefill"] = {
            "issue_summary": state_now.get("issue_summary") or "Customer inquiry resolved",
            "detected_intent": conv.detected_intent or "general",
            "disposition": "escalated_compliance_breach" if failed_cnt > 0 else "resolved_standard",
            "detected_language": analytics.get("latest_language") or "en-IN",
            "compliance_passed_count": passed_cnt,
            "compliance_total_count": len(checklist_now),
            "talk_to_listen_ratio": analytics.get("talk_to_listen_ratio"),
            "dead_air_count": analytics.get("dead_air_count", 0),
            "recommended_followup": (
                "Supervisor review required for compliance failure."
                if failed_cnt > 0
                else "No further follow-up required."
            ),
        }
        conv.metadata_json = meta
    else:
        raise HTTPException(status_code=400, detail="Unsupported conversation status")

    record_agent_action(
        db=db,
        conversation_id=conv.id,
        agent_id=actor.id,
        action_type=action_name,
        payload={"status": conv.status},
    )
    db.commit()
    db.refresh(conv)

    if target_status == "closed":
        enqueue_qa_evaluation(db=db, conversation_id=conv.id)
        db.refresh(conv)

    return serialize_snapshot(db, conv)
