from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import Conversation, Message
from app.models.user import User
from app.schemas.domain import (
    AgentActionCreateRequest,
    ConversationCreateRequest,
    ConversationDetailOut,
    ConversationMessageCreateRequest,
    ConversationOut,
    MessageOut,
)
from app.services.copilot.auto_reply import (
    cancel_auto_reply,
    maybe_schedule_auto_reply_from_snapshot,
)
from app.services.copilot.orchestrator import (
    process_agent_message,
    process_customer_message,
    record_agent_action,
    serialize_snapshot,
    transition_conversation_status,
)
from app.services.copilot.ws_manager import ws_manager

router = APIRouter(prefix="/conversations", tags=["conversations"])


def _to_conversation_out(conv: Conversation, agent_name: str | None) -> ConversationOut:
    duration: int | None = None
    if conv.ended_at and conv.started_at:
        duration = max(0, int((conv.ended_at - conv.started_at).total_seconds()))
    return ConversationOut(
        id=conv.id,
        customer_id=conv.customer_id,
        customer_name=conv.customer_name,
        customer_tier=conv.customer_tier,
        agent_id=conv.agent_id,
        agent_name=agent_name,
        channel=conv.channel,
        status=conv.status,
        detected_intent=conv.detected_intent,
        overall_sentiment=conv.overall_sentiment,
        duration_seconds=duration,
        started_at=conv.started_at,
        ended_at=conv.ended_at,
    )


def _get_authorized_conv(
    db: Session, conversation_id: uuid.UUID, current_user: User
) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if current_user.role == "agent" and conv.agent_id != current_user.id:
        raise HTTPException(
            status_code=403, detail="Not authorized to access this conversation"
        )
    return conv


def _build_filtered_conversations_stmt(
    current_user: User,
    status_filter: str | None,
    channel: str | None,
    q: str | None,
):
    stmt = select(Conversation)
    if current_user.role == "agent":
        stmt = stmt.where(Conversation.agent_id == current_user.id)
    if status_filter:
        stmt = stmt.where(Conversation.status == status_filter)
    if channel:
        stmt = stmt.where(Conversation.channel == channel)
    if q and q.strip():
        needle = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Conversation.customer_id.ilike(needle),
                Conversation.customer_name.ilike(needle),
            )
        )
    return stmt


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    response: Response,
    status_filter: str | None = Query(default=None, alias="status"),
    channel: str | None = Query(default=None),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ConversationOut]:
    base_stmt = _build_filtered_conversations_stmt(
        current_user=current_user,
        status_filter=status_filter,
        channel=channel,
        q=q,
    )
    total = int(
        db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    offset = (page - 1) * page_size
    conversations = db.scalars(
        base_stmt.order_by(Conversation.started_at.desc())
        .offset(offset)
        .limit(page_size)
    ).all()
    users_by_id = {u.id: u.name for u in db.scalars(select(User)).all()}

    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page"] = str(page)
    response.headers["X-Page-Size"] = str(page_size)

    return [
        _to_conversation_out(
            conv, users_by_id.get(conv.agent_id) if conv.agent_id else None
        )
        for conv in conversations
    ]


@router.get("/paged")
def list_conversations_paged(
    status_filter: str | None = Query(default=None, alias="status"),
    channel: str | None = Query(default=None),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return SQL-paginated conversations with total count metadata."""
    base_stmt = _build_filtered_conversations_stmt(
        current_user=current_user,
        status_filter=status_filter,
        channel=channel,
        q=q,
    )
    total = int(
        db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    total_pages = max(1, (total + page_size - 1) // page_size)
    safe_page = min(page, total_pages)
    offset = (safe_page - 1) * page_size
    conversations = db.scalars(
        base_stmt.order_by(Conversation.started_at.desc())
        .offset(offset)
        .limit(page_size)
    ).all()
    users_by_id = {u.id: u.name for u in db.scalars(select(User)).all()}
    items = [
        _to_conversation_out(
            conv, users_by_id.get(conv.agent_id) if conv.agent_id else None
        ).model_dump(mode="json")
        for conv in conversations
    ]
    return {
        "items": items,
        "total": total,
        "page": safe_page,
        "page_size": page_size,
        "total_pages": total_pages,
    }


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConversationOut:
    conv = Conversation(
        customer_id=payload.customer_id.strip(),
        customer_name=payload.customer_name.strip(),
        customer_tier=payload.customer_tier,
        channel=payload.channel,
        agent_id=current_user.id,
        status="active",
        metadata_json={"sentiment_trajectory": [], "checklist_overrides": {}},
    )
    db.add(conv)
    db.flush()
    record_agent_action(
        db=db,
        conversation_id=conv.id,
        agent_id=current_user.id,
        action_type="conversation_started",
        payload={"channel": payload.channel, "customer_id": conv.customer_id},
    )
    db.commit()
    db.refresh(conv)
    return _to_conversation_out(conv, current_user.name)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation_detail(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ConversationDetailOut:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    agent_name = None
    if conv.agent_id:
        agent = db.get(User, conv.agent_id)
        agent_name = agent.name if agent else None

    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.timestamp.asc())
    ).all()

    base = _to_conversation_out(conv, agent_name)
    return ConversationDetailOut(
        **base.model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.get("/{conversation_id}/copilot")
def get_conversation_snapshot(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    return serialize_snapshot(db, conv)


@router.post("/{conversation_id}/messages", status_code=status.HTTP_201_CREATED)
async def send_conversation_message(
    conversation_id: uuid.UUID,
    payload: ConversationMessageCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    if payload.sender == "customer":
        snapshot = process_customer_message(
            db=db,
            conv=conv,
            raw_content=payload.content,
            confidence_threshold=payload.confidence_threshold,
        )
        maybe_schedule_auto_reply_from_snapshot(
            conv.id,
            snapshot,
            db_override=request.app.dependency_overrides.get(get_db),
        )
    else:
        snapshot = process_agent_message(
            db=db,
            conv=conv,
            agent_user=current_user,
            raw_content=payload.content,
            action_type=payload.action_type or "sent_manual_reply",
            suggestion_id=payload.suggestion_id,
        )
        cancel_auto_reply(conv.id)

    await ws_manager.broadcast(
        str(conv.id),
        {"type": "snapshot", "event": "message_created", "data": snapshot},
    )
    return snapshot


@router.post("/{conversation_id}/pause")
async def pause_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    cancel_auto_reply(conv.id)
    snapshot = transition_conversation_status(db, conv, current_user, "paused")
    await ws_manager.broadcast(
        str(conv.id),
        {"type": "snapshot", "event": "conversation_status", "data": snapshot},
    )
    return snapshot


@router.post("/{conversation_id}/resume")
async def resume_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    snapshot = transition_conversation_status(db, conv, current_user, "active")
    await ws_manager.broadcast(
        str(conv.id),
        {"type": "snapshot", "event": "conversation_status", "data": snapshot},
    )
    return snapshot


@router.post("/{conversation_id}/close")
async def close_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    cancel_auto_reply(conv.id)
    snapshot = transition_conversation_status(db, conv, current_user, "closed")
    await ws_manager.broadcast(
        str(conv.id),
        {"type": "snapshot", "event": "conversation_status", "data": snapshot},
    )
    return snapshot


@router.post("/{conversation_id}/actions", status_code=status.HTTP_201_CREATED)
async def log_conversation_action(
    conversation_id: uuid.UUID,
    payload: AgentActionCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    conv = _get_authorized_conv(db, conversation_id, current_user)
    if payload.action_type == "checklist_toggled":
        item_id = str(payload.payload.get("item_id") or "")
        completed = bool(payload.payload.get("completed"))
        meta = dict(conv.metadata_json or {})
        overrides = dict(meta.get("checklist_overrides") or {})
        if item_id:
            overrides[item_id] = completed
        meta["checklist_overrides"] = overrides
        conv.metadata_json = meta
    elif payload.action_type == "auto_reply_toggled":
        meta = dict(conv.metadata_json or {})
        meta["auto_reply_enabled"] = bool(payload.payload.get("enabled", True))
        conv.metadata_json = meta

    record_agent_action(
        db=db,
        conversation_id=conv.id,
        agent_id=current_user.id,
        action_type=payload.action_type,
        payload=payload.payload,
    )
    db.commit()
    db.refresh(conv)
    snapshot = serialize_snapshot(db, conv)
    if payload.action_type == "auto_reply_toggled":
        if bool(payload.payload.get("enabled", True)):
            maybe_schedule_auto_reply_from_snapshot(
                conv.id,
                snapshot,
                db_override=request.app.dependency_overrides.get(get_db),
            )
        else:
            cancel_auto_reply(conv.id)
    await ws_manager.broadcast(
        str(conv.id),
        {"type": "snapshot", "event": "action_recorded", "data": snapshot},
    )
    return snapshot
