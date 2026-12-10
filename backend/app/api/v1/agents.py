
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import Conversation
from app.models.qa import QAEvaluation
from app.models.user import Team, User
from app.schemas.domain import AgentPerformanceOut

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/performance", response_model=list[AgentPerformanceOut])
def get_agent_performance(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[AgentPerformanceOut]:
    user_stmt = select(User).order_by(User.name.asc())
    if current_user.role == "agent":
        user_stmt = user_stmt.where(User.id == current_user.id)

    users = db.scalars(user_stmt).all()
    teams_by_id = {t.id: t.name for t in db.scalars(select(Team)).all()}
    conversations = db.scalars(select(Conversation)).all()
    evaluations = db.scalars(
        select(QAEvaluation).order_by(QAEvaluation.evaluation_version.desc())
    ).all()
    eval_by_conv = {}
    for e in evaluations:
        if e.conversation_id not in eval_by_conv:
            eval_by_conv[e.conversation_id] = e

    results: list[AgentPerformanceOut] = []
    for user in users:
        if current_user.role in ("manager", "admin") and user.role == "admin":
            # Include agents & managers in performance table; skip pure admin unless they handled chats
            has_chats = any(c.agent_id == user.id for c in conversations)
            if not has_chats:
                continue

        user_convs = [c for c in conversations if c.agent_id == user.id]
        user_evals = [
            eval_by_conv[c.id] for c in user_convs if c.id in eval_by_conv
        ]
        scores = [e.overall_score for e in user_evals if e.overall_score is not None]
        avg_qa = round(sum(scores) / len(scores), 1) if scores else None
        compliant_count = sum(1 for e in user_evals if not (e.flags and len(e.flags) > 0))
        compliance_rate = (
            round((compliant_count / len(user_evals)) * 100, 1) if user_evals else None
        )
        resolved_count = sum(1 for c in user_convs if c.status == "closed")
        resolution_rate = (
            round((resolved_count / len(user_convs)) * 100, 1) if user_convs else None
        )

        results.append(
            AgentPerformanceOut(
                agent_id=user.id,
                agent_name=user.name,
                email=user.email,
                role=user.role,
                team_name=teams_by_id.get(user.team_id) if user.team_id else None,
                qa_score=avg_qa,
                compliance_rate=compliance_rate,
                resolution_rate=resolution_rate,
                conversation_count=len(user_convs),
                trend=[round(s, 1) for s in scores[-6:]],
            )
        )
    return results
