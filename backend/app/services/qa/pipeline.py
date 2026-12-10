from datetime import datetime, timezone
import logging
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.redis_client import check_redis_health
from app.models.conversation import AgentAction, Conversation, Message
from app.models.qa import (
    QAComplianceCheck,
    QAEvaluation,
    QAEvidenceReference,
    QAFlag,
    QAJobLog,
)
from app.services.qa.llm_judge import run_llm_qa_judge
from app.services.qa.rule_engine import run_compliance_rule_engine
from app.services.rag.retrieval import query_knowledge_base

logger = logging.getLogger(__name__)
MAX_QA_RETRIES = 3


def _load_relevant_policies(db: Session, messages: list[Message]) -> list[str]:
    customer_queries = [m.text_redacted for m in messages if m.sender == "customer"]
    if not customer_queries:
        return []
    combined_query = " ".join(customer_queries[-2:])
    rag = query_knowledge_base(
        db=db,
        query=combined_query,
        top_k=3,
        confidence_threshold=0.30,
        log_gaps=False,
    )
    return [
        f"{c.doc_title} (v{c.version}, {c.section_title or 'General'}): {c.content[:280]}"
        for c in rag.citations
    ]


def run_qa_evaluation_pipeline(
    db: Session,
    evaluation_id: uuid.UUID,
    job_log_id: uuid.UUID | None = None,
    simulate_failure: bool = False,
) -> QAEvaluation:
    """Execute Module A (LLM QA Judge) + Module B (Deterministic Rule Engine) with non-overridable compliance caps."""
    ev = db.get(QAEvaluation, evaluation_id)
    if ev is None:
        raise ValueError(f"QAEvaluation {evaluation_id} not found")

    job_log = db.get(QAJobLog, job_log_id) if job_log_id else None
    ev.evaluation_status = "processing"
    if job_log:
        job_log.status = "processing"
    db.commit()

    try:
        if simulate_failure:
            raise RuntimeError("Simulated QA worker execution failure for retry/logging test")

        conv = db.get(Conversation, ev.conversation_id)
        if conv is None:
            raise ValueError(f"Conversation {ev.conversation_id} not found")

        messages = list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.timestamp.asc())
            ).all()
        )
        actions = list(
            db.scalars(
                select(AgentAction)
                .where(AgentAction.conversation_id == conv.id)
                .order_by(AgentAction.created_at.asc())
            ).all()
        )

        # Clear any prior child rows if retrying this version
        db.execute(delete(QAFlag).where(QAFlag.evaluation_id == ev.id))
        db.execute(
            delete(QAEvidenceReference).where(QAEvidenceReference.evaluation_id == ev.id)
        )
        db.execute(
            delete(QAComplianceCheck).where(QAComplianceCheck.evaluation_id == ev.id)
        )

        policy_snippets = _load_relevant_policies(db, messages)

        # MODULE A: LLM QA Judge (Pydantic-validated)
        judge_out, judge_provider = run_llm_qa_judge(
            conv=conv,
            messages=messages,
            actions=actions,
            policy_snippets=policy_snippets,
        )

        # MODULE B: Deterministic Compliance Rule Engine
        rule_summary = run_compliance_rule_engine(
            db=db,
            conv=conv,
            messages=messages,
        )

        # NON-OVERRIDABLE DETERMINISTIC COMPLIANCE ENFORCEMENT:
        # LLM scores cannot mask or override deterministic compliance violations.
        max_compliance_from_rules = round(25.0 * rule_summary.pass_ratio, 1)
        final_compliance = min(judge_out.compliance_adherence, max_compliance_from_rules)
        if rule_summary.critical_or_high_failures > 0:
            final_compliance = min(
                final_compliance, max(0.0, 14.0 - 4.0 * (rule_summary.critical_or_high_failures - 1))
            )

        raw_total = round(
            judge_out.policy_accuracy
            + final_compliance
            + judge_out.empathy_and_tone
            + judge_out.resolution_quality,
            1,
        )

        # Cap overall score if critical/high deterministic compliance failures occurred
        has_critical = any(
            (not c.passed) and c.severity == "critical" for c in rule_summary.checks
        )
        if has_critical:
            final_total = min(raw_total, 62.0)
        elif rule_summary.critical_or_high_failures > 0:
            final_total = min(raw_total, 74.0)
        else:
            final_total = raw_total

        if has_critical:
            risk_level = "critical"
        elif rule_summary.critical_or_high_failures > 0 or final_total < 75.0:
            risk_level = "high"
        elif rule_summary.flags or final_total < 85.0:
            risk_level = "medium"
        else:
            risk_level = "low"

        # Persist QA Compliance Checks & Flags
        for chk in rule_summary.checks:
            db.add(
                QAComplianceCheck(
                    evaluation_id=ev.id,
                    rule_id=chk.rule_id,
                    rule_code=chk.rule_code,
                    rule_name=chk.rule_name,
                    category=chk.category,
                    passed=chk.passed,
                    severity=chk.severity,
                    deterministic=chk.deterministic,
                    evidence_excerpt=chk.evidence_excerpt,
                    details=chk.details,
                )
            )
            if not chk.passed:
                db.add(
                    QAFlag(
                        evaluation_id=ev.id,
                        flag_code=chk.rule_code,
                        title=chk.rule_name,
                        severity=chk.severity,
                        source_module="compliance_rule_engine",
                        description=chk.details,
                    )
                )

        # Add LLM negative behaviors as soft QA flags if not already flagged
        for idx, neg in enumerate(judge_out.negative_behaviors, start=1):
            db.add(
                QAFlag(
                    evaluation_id=ev.id,
                    flag_code=f"LLM_BEHAVIOR_{idx}",
                    title="QA Judge Observation",
                    severity="medium",
                    source_module="llm_qa_judge",
                    description=neg,
                )
            )

        # Persist Evidence References
        valid_msg_ids = {str(m.id) for m in messages}
        for ref in judge_out.evidence_references:
            msg_uuid = (
                uuid.UUID(ref.message_id)
                if ref.message_id and ref.message_id in valid_msg_ids
                else None
            )
            db.add(
                QAEvidenceReference(
                    evaluation_id=ev.id,
                    message_id=msg_uuid,
                    source_type=ref.source_type,
                    reference_label=ref.reference_label,
                    excerpt=ref.excerpt,
                    observation=ref.observation,
                )
            )

        ev.overall_score = final_total
        ev.sub_scores = {
            "policy_accuracy": round(judge_out.policy_accuracy, 1),
            "compliance_adherence": round(final_compliance, 1),
            "empathy_and_tone": round(judge_out.empathy_and_tone, 1),
            "resolution_quality": round(judge_out.resolution_quality, 1),
        }
        ev.flags = rule_summary.flags
        ev.risk_level = risk_level
        ev.summary_bullets = judge_out.summary_bullets
        ev.summary = " ".join(judge_out.summary_bullets)
        ev.score_justification = (
            judge_out.score_justification
            + (
                f" [Compliance Cap Applied: {rule_summary.passed_count}/{rule_summary.total_count} deterministic checks passed.]"
                if final_total < raw_total or final_compliance < judge_out.compliance_adherence
                else ""
            )
        )
        ev.positive_behaviors = judge_out.positive_behaviors
        ev.negative_behaviors = judge_out.negative_behaviors
        ev.missed_opportunities = judge_out.missed_opportunities
        ev.rule_results = [
            {
                "rule_code": c.rule_code,
                "rule_name": c.rule_name,
                "category": c.category,
                "passed": c.passed,
                "severity": c.severity,
                "details": c.details,
            }
            for c in rule_summary.checks
        ]
        ev.coaching_notes = judge_out.missed_opportunities
        ev.provider_mode = f"{judge_provider}+deterministic_rules"
        ev.evaluation_status = "completed"
        ev.error_message = None
        ev.evaluated_at = datetime.now(timezone.utc)

        if job_log:
            job_log.status = "completed"
            job_log.error_message = None

        db.commit()
        db.refresh(ev)
        return ev

    except Exception as exc:  # noqa: BLE001
        logger.exception("QA evaluation %s failed: %s", evaluation_id, exc)
        ev.retry_count += 1
        ev.evaluation_status = "failed"
        ev.error_message = str(exc)
        if job_log:
            job_log.attempt = ev.retry_count
            job_log.status = "failed"
            job_log.error_message = str(exc)
        db.commit()
        db.refresh(ev)
        return ev


def enqueue_qa_evaluation(
    db: Session,
    conversation_id: uuid.UUID,
    force_new_version: bool = False,
    execute_inline_when_no_redis: bool = True,
    simulate_failure: bool = False,
) -> tuple[QAEvaluation, QAJobLog, bool]:
    """Queue a conversation for QA evaluation with duplicate prevention & versioning."""
    # Duplicate active job prevention
    if not force_new_version:
        active_existing = db.scalar(
            select(QAEvaluation).where(
                QAEvaluation.conversation_id == conversation_id,
                QAEvaluation.evaluation_status.in_(("queued", "processing")),
            )
        )
        if active_existing is not None:
            dup_log = QAJobLog(
                conversation_id=conversation_id,
                evaluation_id=active_existing.id,
                status="skipped_duplicate",
                attempt=active_existing.retry_count,
                max_retries=MAX_QA_RETRIES,
                queue_backend="deduplicated",
                error_message="Prevented duplicate QA job while evaluation is already queued or processing.",
            )
            db.add(dup_log)
            db.commit()
            db.refresh(dup_log)
            return active_existing, dup_log, True

        # Also avoid duplicating a completed v1 unless force_new_version=True
        completed_existing = db.scalar(
            select(QAEvaluation)
            .where(QAEvaluation.conversation_id == conversation_id)
            .order_by(QAEvaluation.evaluation_version.desc())
        )
        if completed_existing is not None and completed_existing.evaluation_status == "completed":
            dup_log = QAJobLog(
                conversation_id=conversation_id,
                evaluation_id=completed_existing.id,
                status="skipped_duplicate",
                attempt=completed_existing.retry_count,
                max_retries=MAX_QA_RETRIES,
                queue_backend="deduplicated",
                error_message="Evaluation already completed for current conversation state.",
            )
            db.add(dup_log)
            db.commit()
            db.refresh(dup_log)
            return completed_existing, dup_log, True

    max_ver = db.scalar(
        select(func.max(QAEvaluation.evaluation_version)).where(
            QAEvaluation.conversation_id == conversation_id
        )
    )
    next_version = (max_ver or 0) + 1

    ev = QAEvaluation(
        conversation_id=conversation_id,
        evaluation_version=next_version,
        evaluation_status="queued",
        human_review_status="pending_review",
    )
    db.add(ev)
    db.flush()

    redis_ok = check_redis_health().get("connected", False)
    queue_backend = "celery_redis" if redis_ok else "inline_dev_fallback"

    job_log = QAJobLog(
        conversation_id=conversation_id,
        evaluation_id=ev.id,
        status="queued",
        attempt=1,
        max_retries=MAX_QA_RETRIES,
        queue_backend=queue_backend,
    )
    db.add(job_log)
    db.commit()
    db.refresh(ev)
    db.refresh(job_log)

    if redis_ok:
        try:
            from app.workers.qa_tasks import evaluate_conversation_qa_task

            async_res = evaluate_conversation_qa_task.apply_async(
                args=[str(ev.id), str(job_log.id)]
            )
            job_log.task_id = str(async_res.id)
            db.commit()
            db.refresh(job_log)
            return ev, job_log, False
        except Exception as exc:  # noqa: BLE001
            logger.warning("Celery enqueue failed (%s); falling back to inline runner", exc)
            job_log.queue_backend = "inline_dev_fallback"
            db.commit()

    if execute_inline_when_no_redis:
        ev = run_qa_evaluation_pipeline(
            db=db,
            evaluation_id=ev.id,
            job_log_id=job_log.id,
            simulate_failure=simulate_failure,
        )
        db.refresh(job_log)

    return ev, job_log, False
