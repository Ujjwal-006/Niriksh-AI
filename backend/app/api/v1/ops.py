from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core import metrics
from app.core.rate_limit import rate_limiter
from app.db.redis_client import check_redis_health
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.qa import QAJobLog
from app.models.settings import SystemSetting
from app.models.user import User
from app.services.copilot.ws_manager import ws_manager
from app.services.ops.audit import write_audit_log
from app.services.ops.backup import create_database_backup, list_database_backups

router = APIRouter(tags=["operations"])


class SettingsUpdateRequest(BaseModel):
    llm_provider: str | None = None
    stt_provider: str | None = None
    notify_escalations: bool | None = None
    notify_qa_flags: bool | None = None
    mfa_enforced: bool | None = None
    rag_confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    rate_limit_rpm: int | None = Field(default=None, ge=10, le=5000)


DEFAULT_WORKSPACE_SETTINGS: dict[str, Any] = {
    "llm_provider": "auto",
    "stt_provider": "auto",
    "notify_escalations": True,
    "notify_qa_flags": True,
    "mfa_enforced": False,
    "rag_confidence_threshold": 0.36,
    "rate_limit_rpm": 240,
}


def _load_workspace_settings(db: Session) -> dict[str, Any]:
    row = db.get(SystemSetting, "workspace_config")
    merged = dict(DEFAULT_WORKSPACE_SETTINGS)
    if row and isinstance(row.value_json, dict):
        merged.update(row.value_json)
    return merged


@router.get("/settings")
def get_workspace_settings(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return persistent workspace configuration plus safe (masked) secret readiness flags."""
    settings = get_settings()
    return {
        "config": _load_workspace_settings(db),
        "environment": settings.ENVIRONMENT,
        "secrets_status": settings.masked_secrets_status(),
    }


@router.put("/settings")
def update_workspace_settings(
    payload: SettingsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Persist workspace AI/voice/security preferences and record an audit log."""
    current = _load_workspace_settings(db)
    updates = payload.model_dump(exclude_none=True)
    current.update(updates)

    row = db.get(SystemSetting, "workspace_config")
    if row is None:
        row = SystemSetting(
            key="workspace_config",
            value_json=current,
            updated_by=current_user.id,
        )
        db.add(row)
    else:
        row.value_json = current
        row.updated_by = current_user.id

    write_audit_log(
        db=db,
        action="settings.updated",
        resource_type="system_setting",
        resource_id="workspace_config",
        actor=current_user,
        ip_address=request.client.host if request.client else None,
        metadata={"updated_fields": sorted(list(updates.keys()))},
    )
    db.commit()
    return {
        "config": current,
        "secrets_status": get_settings().masked_secrets_status(),
    }


@router.get("/ops/metrics")
def get_ops_metrics(
    _: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Return live API latency percentiles, error counters, WS active rooms, and provider modes."""
    settings = get_settings()
    snap = metrics.snapshot()
    ws_counts = ws_manager.stats() if hasattr(ws_manager, "stats") else {}
    return {
        **snap,
        "rate_limiter_enabled": settings.RATE_LIMIT_ENABLED,
        "rate_limiter_backend": rate_limiter.last_backend,
        "redis": check_redis_health(),
        "websocket": ws_counts,
        "secrets_status": settings.masked_secrets_status(),
    }


@router.get("/ops/jobs")
def get_background_jobs(
    limit: int = Query(default=30, ge=1, le=200),
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Monitor background QA worker queue counts and recent job executions."""
    counts_rows = db.execute(
        select(QAJobLog.status, func.count(QAJobLog.id)).group_by(QAJobLog.status)
    ).all()
    counts = {str(st): int(cnt) for st, cnt in counts_rows}

    stmt = select(QAJobLog).order_by(QAJobLog.created_at.desc())
    if status_filter:
        stmt = stmt.where(QAJobLog.status == status_filter)
    jobs = list(db.scalars(stmt.limit(limit)).all())

    return {
        "redis": check_redis_health(),
        "counts": {
            "queued": counts.get("queued", 0),
            "processing": counts.get("processing", 0),
            "completed": counts.get("completed", 0),
            "failed": counts.get("failed", 0),
            "retrying": counts.get("retrying", 0),
        },
        "total_jobs": sum(counts.values()),
        "jobs": [
            {
                "id": str(j.id),
                "conversation_id": str(j.conversation_id),
                "evaluation_id": str(j.evaluation_id) if j.evaluation_id else None,
                "task_id": j.task_id,
                "status": j.status,
                "attempt": j.attempt,
                "max_retries": j.max_retries,
                "queue_backend": j.queue_backend,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
                "updated_at": j.updated_at.isoformat(),
            }
            for j in jobs
        ],
    }


@router.get("/ops/audit-logs")
def list_audit_logs(
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Retrieve paginated security and operational audit logs."""
    stmt = select(AuditLog)
    count_stmt = select(func.count(AuditLog.id))
    if action:
        stmt = stmt.where(AuditLog.action == action)
        count_stmt = count_stmt.where(AuditLog.action == action)
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
        count_stmt = count_stmt.where(AuditLog.resource_type == resource_type)

    total = int(db.scalar(count_stmt) or 0)
    rows = list(
        db.scalars(
            stmt.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            {
                "id": str(r.id),
                "actor_id": str(r.actor_id) if r.actor_id else None,
                "actor_email": r.actor_email,
                "actor_role": r.actor_role,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "status": r.status,
                "ip_address": r.ip_address,
                "metadata": r.metadata_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }


@router.get("/ops/backups")
def get_backups(
    _: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """List verified database backups on storage."""
    settings = get_settings()
    return {
        "backup_dir": settings.BACKUP_DIR,
        "backups": list_database_backups(settings.BACKUP_DIR),
    }


@router.post("/ops/backups", status_code=status.HTTP_201_CREATED)
def trigger_backup(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Trigger an atomic verified database backup and log the audit event."""
    settings = get_settings()
    try:
        result = create_database_backup(settings.DATABASE_URL, settings.BACKUP_DIR)
    except Exception as exc:  # noqa: BLE001
        write_audit_log(
            db=db,
            action="ops.backup_failed",
            resource_type="database",
            actor=current_user,
            status="failure",
            ip_address=request.client.host if request.client else None,
            metadata={"error": str(exc)},
            commit=True,
        )
        raise HTTPException(status_code=500, detail=f"Backup failed: {exc}") from exc

    write_audit_log(
        db=db,
        action="ops.backup_created",
        resource_type="database",
        resource_id=result["filename"],
        actor=current_user,
        status="success",
        ip_address=request.client.host if request.client else None,
        metadata={"size_bytes": result["size_bytes"], "sha256": result["sha256"]},
        commit=True,
    )
    return result
