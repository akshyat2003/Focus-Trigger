from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditEvent


@dataclass(frozen=True)
class Actor:
    type: str  # ADMIN, SYSTEM, READER, DEVICE
    id: str | None = None
    name: str | None = None


SYSTEM = Actor("SYSTEM", None, "system")


def record(
    s: Session,
    actor: Actor,
    action: str,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str | None = None,
) -> AuditEvent:
    ev = AuditEvent(
        actor_type=actor.type,
        actor_id=actor.id,
        actor_name=actor.name,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_json=before,
        after_json=after,
        reason=reason,
    )
    s.add(ev)
    return ev
