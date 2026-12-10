import logging
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.user import User

logger = logging.getLogger(__name__)


def write_audit_log(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor: User | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    status: str = "success",
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    """Persist an immutable security/operational audit record."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_email=(actor.email if actor else actor_email),
        actor_role=(actor.role if actor else actor_role),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        status=status,
        ip_address=ip_address,
        metadata_json=metadata or {},
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    else:
        db.flush()
    return entry


def safe_audit_log(
    db: Session,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor: User | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    status: str = "success",
    ip_address: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> uuid.UUID | None:
    try:
        entry = write_audit_log(
            db=db,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            actor=actor,
            actor_email=actor_email,
            actor_role=actor_role,
            status=status,
            ip_address=ip_address,
            metadata=metadata,
            commit=True,
        )
        return entry.id
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to persist audit log action=%s: %s", action, exc)
        return None
