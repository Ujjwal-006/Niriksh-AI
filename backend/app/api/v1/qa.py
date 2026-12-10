from datetime import datetime, timezone
import json
from typing import Any
import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models.conversation import AgentAction, Conversation, Message
from app.models.qa import (
    ComplianceRule,
    QAComplianceCheck,
    QAEvaluation,
    QAEvidenceReference,
    QAFlag,
    QAJobLog,
)
from app.models.user import User
from app.schemas.domain import (
    ComplianceRuleCreateRequest,
    ComplianceRuleOut,
    MessageOut,
    QAComplianceCheckOut,
    QAEvaluationDetailOut,
    QAEvaluationOut,
    QAEvidenceReferenceOut,
    QAFlagOut,
    QAHumanReviewRequest,
    QAJobLogOut,
    QATriggerRequest,
    QATriggerResponse,
)
from app.services.ops.audit import write_audit_log
from app.services.qa.pipeline import enqueue_qa_evaluation, run_qa_evaluation_pipeline
from app.services.qa.radar import (
    build_radar_queue,
    compute_auto_flags,
    compute_resolution_status,
    export_radar_csv,
)

router = APIRouter(prefix="/qa", tags=["qa"])


def _format_evaluation(
    ev: QAEvaluation, conv: Conversation | None, agent_name: str
) -> QAEvaluationOut:
    compliance_status = "flagged" if (ev.flags and len(ev.flags) > 0) else "compliant"
    sentiment = conv.overall_sentiment if conv and conv.overall_sentiment else "neutral"
    ticket_id = f"QA-{str(ev.id).split('-')[0].upper()}-v{ev.evaluation_version}"
    return QAEvaluationOut(
        id=ev.id,
        ticket_id=ticket_id,
        conversation_id=ev.conversation_id,
        evaluation_version=ev.evaluation_version,
        agent_name=agent_name,
        overall_score=ev.overall_score,
        sub_scores=ev.sub_scores or {},
        flags=ev.flags or [],
        compliance_status=compliance_status,
        sentiment=sentiment,
        evaluation_status=ev.evaluation_status,
        human_review_status=ev.human_review_status,
        risk_level=ev.risk_level,
        provider_mode=ev.provider_mode,
        retry_count=ev.retry_count,
        summary=ev.summary,
        evaluated_at=ev.evaluated_at,
        created_at=ev.created_at,
    )


def _format_evaluation_detail(
    db: Session, ev: QAEvaluation, conv: Conversation | None, agent_name: str
) -> QAEvaluationDetailOut:
    base = _format_evaluation(ev, conv, agent_name)
    flags = list(
        db.scalars(
            select(QAFlag).where(QAFlag.evaluation_id == ev.id).order_by(QAFlag.created_at.asc())
        ).all()
    )
    evidence = list(
        db.scalars(
            select(QAEvidenceReference)
            .where(QAEvidenceReference.evaluation_id == ev.id)
            .order_by(QAEvidenceReference.created_at.asc())
        ).all()
    )
    checks = list(
        db.scalars(
            select(QAComplianceCheck)
            .where(QAComplianceCheck.evaluation_id == ev.id)
            .order_by(QAComplianceCheck.created_at.asc())
        ).all()
    )
    jobs = list(
        db.scalars(
            select(QAJobLog)
            .where(QAJobLog.evaluation_id == ev.id)
            .order_by(QAJobLog.created_at.desc())
        ).all()
    )

    messages = (
        list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conv.id)
                .order_by(Message.timestamp.asc())
            ).all()
        )
        if conv
        else []
    )
    actions = (
        list(
            db.scalars(
                select(AgentAction)
                .where(AgentAction.conversation_id == conv.id)
                .order_by(AgentAction.created_at.asc())
            ).all()
        )
        if conv
        else []
    )

    # Extract retrieved policies & suggestions history from copilot_payload across turns
    retrieved_policies: list[dict[str, Any]] = []
    seen_chunks: set[str] = set()
    suggestions_history: list[dict[str, Any]] = []
    for m in messages:
        cp = m.copilot_payload or {}
        for cit in cp.get("citations") or []:
            ck = str(cit.get("chunk_id") or cit.get("doc_title") or "")
            if ck and ck not in seen_chunks:
                seen_chunks.add(ck)
                retrieved_policies.append(cit)
        for sug in cp.get("suggestions") or []:
            suggestions_history.append(
                {
                    "turn_timestamp": m.timestamp.isoformat(),
                    **sug,
                }
            )

    auto_flags = compute_auto_flags(conv, ev, checks, messages) if conv else []
    res_status = compute_resolution_status(conv, ev) if conv else "unknown"

    return QAEvaluationDetailOut(
        **base.model_dump(),
        summary_bullets=ev.summary_bullets or [],
        score_justification=ev.score_justification,
        positive_behaviors=ev.positive_behaviors or [],
        negative_behaviors=ev.negative_behaviors or [],
        missed_opportunities=ev.missed_opportunities or [],
        error_message=ev.error_message,
        human_reviewer_id=ev.human_reviewer_id,
        human_review_notes=ev.human_review_notes,
        human_override_score=ev.human_override_score,
        human_override_reason=ev.human_override_reason,
        original_ai_score=ev.original_ai_score,
        reviewed_at=ev.reviewed_at,
        auto_flags=auto_flags,
        resolution_status=res_status,
        transcript=[MessageOut.model_validate(m) for m in messages],
        retrieved_policies=retrieved_policies,
        suggestions_history=suggestions_history,
        agent_actions=[
            {
                "id": str(a.id),
                "action_type": a.action_type,
                "payload_json": a.payload_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ],
        qa_flags=[QAFlagOut.model_validate(f) for f in flags],
        evidence_references=[QAEvidenceReferenceOut.model_validate(e) for e in evidence],
        compliance_checks=[QAComplianceCheckOut.model_validate(c) for c in checks],
        job_logs=[QAJobLogOut.model_validate(j) for j in jobs],
    )


@router.get("/radar")
def get_qa_radar_queue(
    q: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    agent_id: uuid.UUID | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    min_score: float | None = Query(default=None, ge=0.0, le=100.0),
    max_score: float | None = Query(default=None, ge=0.0, le=100.0),
    has_violations: bool | None = Query(default=None),
    sentiment: str | None = Query(default=None),
    resolution_status: str | None = Query(default=None),
    evaluation_status: str | None = Query(default=None),
    priority_only: str | None = Query(default=None),
    sort_by: str = Query(default="priority"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Paginated, filtered, prioritized Manager QA Radar queue (bottom 5-10% prioritized)."""
    return build_radar_queue(
        db=db,
        current_user=current_user,
        q=q,
        date_from=date_from,
        date_to=date_to,
        agent_id=agent_id,
        team_id=team_id,
        min_score=min_score,
        max_score=max_score,
        has_violations=has_violations,
        sentiment=sentiment,
        resolution_status=resolution_status,
        evaluation_status=evaluation_status,
        priority_only=priority_only,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/export")
def export_qa_radar_report(
    export_format: str = Query(default="csv", alias="format", pattern="^(csv|json)$"),
    q: str | None = Query(default=None),
    agent_id: uuid.UUID | None = Query(default=None),
    team_id: uuid.UUID | None = Query(default=None),
    min_score: float | None = Query(default=None, ge=0.0, le=100.0),
    max_score: float | None = Query(default=None, ge=0.0, le=100.0),
    has_violations: bool | None = Query(default=None),
    sentiment: str | None = Query(default=None),
    resolution_status: str | None = Query(default=None),
    priority_only: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    """Export filtered QA Radar report as CSV or JSON."""
    data = build_radar_queue(
        db=db,
        current_user=current_user,
        q=q,
        agent_id=agent_id,
        team_id=team_id,
        min_score=min_score,
        max_score=max_score,
        has_violations=has_violations,
        sentiment=sentiment,
        resolution_status=resolution_status,
        priority_only=priority_only,
        page=1,
        page_size=500,
    )
    if export_format == "json":
        return Response(
            content=json.dumps(data, indent=2),
            media_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="pulsedesk_qa_radar_report.json"'
            },
        )
    csv_body = export_radar_csv(data["items"])
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="pulsedesk_qa_radar_report.csv"'
        },
    )


@router.get("/evaluations", response_model=list[QAEvaluationOut])
def list_qa_evaluations(
    status_filter: str | None = Query(default=None, alias="status"),
    include_all_versions: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[QAEvaluationOut]:
    evaluations = db.scalars(
        select(QAEvaluation).order_by(
            QAEvaluation.created_at.desc(), QAEvaluation.evaluation_version.desc()
        )
    ).all()
    convs_by_id = {c.id: c for c in db.scalars(select(Conversation)).all()}
    users_by_id = {u.id: u.name for u in db.scalars(select(User)).all()}

    results: list[QAEvaluationOut] = []
    seen_convs: set[uuid.UUID] = set()
    for ev in evaluations:
        if not include_all_versions and ev.conversation_id in seen_convs:
            continue
        seen_convs.add(ev.conversation_id)

        conv = convs_by_id.get(ev.conversation_id)
        if current_user.role == "agent" and (
            conv is None or conv.agent_id != current_user.id
        ):
            continue
        if status_filter and ev.evaluation_status != status_filter:
            continue
        agent_name = (
            users_by_id.get(conv.agent_id, "Unassigned")
            if conv and conv.agent_id
            else "Unassigned"
        )
        results.append(_format_evaluation(ev, conv, agent_name))
    return results


@router.get("/evaluations/{evaluation_id}", response_model=QAEvaluationDetailOut)
def get_qa_evaluation(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> QAEvaluationDetailOut:
    ev = db.get(QAEvaluation, evaluation_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="QA evaluation not found")
    conv = db.get(Conversation, ev.conversation_id)
    if current_user.role == "agent" and (conv is None or conv.agent_id != current_user.id):
        raise HTTPException(status_code=403, detail="Not authorized to view this QA evaluation")
    agent_name = "Unassigned"
    if conv and conv.agent_id:
        user = db.get(User, conv.agent_id)
        if user:
            agent_name = user.name
    return _format_evaluation_detail(db, ev, conv, agent_name)


@router.post("/evaluations/trigger/{conversation_id}", response_model=QATriggerResponse)
def trigger_qa_evaluation(
    conversation_id: uuid.UUID,
    payload: QATriggerRequest | None = Body(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> QATriggerResponse:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    req = payload or QATriggerRequest()
    ev, job_log, deduplicated = enqueue_qa_evaluation(
        db=db,
        conversation_id=conv.id,
        force_new_version=req.force_new_version,
        simulate_failure=req.simulate_failure,
    )
    agent_name = "Unassigned"
    if conv.agent_id:
        u = db.get(User, conv.agent_id)
        if u:
            agent_name = u.name

    return QATriggerResponse(
        evaluation=_format_evaluation_detail(db, ev, conv, agent_name),
        job_log=QAJobLogOut.model_validate(job_log),
        deduplicated=deduplicated,
    )


@router.post("/evaluations/{evaluation_id}/retry", response_model=QAEvaluationDetailOut)
def retry_qa_evaluation(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> QAEvaluationDetailOut:
    ev = db.get(QAEvaluation, evaluation_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="QA evaluation not found")

    retry_log = QAJobLog(
        conversation_id=ev.conversation_id,
        evaluation_id=ev.id,
        status="retrying",
        attempt=ev.retry_count + 1,
        max_retries=3,
        queue_backend="inline_retry",
    )
    db.add(retry_log)
    db.commit()
    db.refresh(retry_log)

    ev = run_qa_evaluation_pipeline(db=db, evaluation_id=ev.id, job_log_id=retry_log.id)
    conv = db.get(Conversation, ev.conversation_id)
    agent_name = "Unassigned"
    if conv and conv.agent_id:
        u = db.get(User, conv.agent_id)
        if u:
            agent_name = u.name
    return _format_evaluation_detail(db, ev, conv, agent_name)


@router.patch("/evaluations/{evaluation_id}/review", response_model=QAEvaluationDetailOut)
def review_qa_evaluation(
    evaluation_id: uuid.UUID,
    payload: QAHumanReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> QAEvaluationDetailOut:
    ev = db.get(QAEvaluation, evaluation_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="QA evaluation not found")

    if payload.override_overall_score is not None:
        reason = (payload.override_reason or "").strip()
        if len(reason) < 5:
            raise HTTPException(
                status_code=400,
                detail="override_reason (min 5 characters) is required when overriding QA score.",
            )
        if ev.original_ai_score is None:
            ev.original_ai_score = ev.overall_score
        ev.human_override_score = round(payload.override_overall_score, 1)
        ev.human_override_reason = reason
        ev.overall_score = round(payload.override_overall_score, 1)

    ev.human_review_status = payload.human_review_status
    ev.human_reviewer_id = current_user.id
    ev.human_review_notes = payload.human_review_notes
    ev.reviewed_at = datetime.now(timezone.utc)
    if payload.human_review_status in ("reviewed", "approved"):
        ev.evaluation_status = payload.human_review_status
    write_audit_log(
        db=db,
        action="qa.human_review_submitted",
        resource_type="qa_evaluation",
        resource_id=str(ev.id),
        actor=current_user,
        metadata={
            "conversation_id": str(ev.conversation_id),
            "human_review_status": payload.human_review_status,
            "override_score": payload.override_overall_score,
        },
    )
    db.commit()
    db.refresh(ev)

    conv = db.get(Conversation, ev.conversation_id)
    agent_name = "Unassigned"
    if conv and conv.agent_id:
        u = db.get(User, conv.agent_id)
        if u:
            agent_name = u.name
    return _format_evaluation_detail(db, ev, conv, agent_name)


@router.get("/jobs", response_model=list[QAJobLogOut])
def list_qa_job_logs(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> list[QAJobLogOut]:
    logs = db.scalars(select(QAJobLog).order_by(QAJobLog.created_at.desc()).limit(50)).all()
    return [QAJobLogOut.model_validate(j) for j in logs]


@router.get("/rules", response_model=list[ComplianceRuleOut])
def list_compliance_rules(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[ComplianceRuleOut]:
    rules = db.scalars(
        select(ComplianceRule).order_by(ComplianceRule.created_at.desc())
    ).all()
    return [ComplianceRuleOut.model_validate(r) for r in rules]


@router.post(
    "/rules",
    response_model=ComplianceRuleOut,
    status_code=status.HTTP_201_CREATED,
)
def create_compliance_rule(
    payload: ComplianceRuleCreateRequest,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> ComplianceRuleOut:
    rule = ComplianceRule(
        name=payload.name.strip(),
        description=payload.description.strip(),
        category=payload.category.strip(),
        applies_to_intent=payload.applies_to_intent,
        severity=payload.severity,
        weight=payload.weight,
        detection_keywords=[k.strip() for k in payload.detection_keywords if k.strip()],
        is_active=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return ComplianceRuleOut.model_validate(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_compliance_rule(
    rule_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> None:
    rule = db.get(ComplianceRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Compliance rule not found")
    db.delete(rule)
    db.commit()
