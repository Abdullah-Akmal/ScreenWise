"""Audit trail: who did what, for compliance."""

import uuid

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def record(
    db: Session,
    *,
    org_id: uuid.UUID,
    action: str,
    entity: str,
    entity_id: object = None,
    user: User | None = None,
    detail: dict | None = None,
) -> None:
    """Add an audit row to the current transaction (the caller commits)."""
    db.add(
        AuditLog(
            org_id=org_id,
            user_id=user.id if user else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            detail=detail or {},
        )
    )
