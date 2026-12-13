"""Policy lineages, immutable published versions and desired-state resolution
(PRD section 7)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Policy,
    PolicyPackage,
    PolicyVersion,
    PolicyVersionStatus,
    PresenceSession,
    Zone,
    utcnow,
)
from . import audit, config_service
from .audit import Actor
from .errors import Conflict, DomainError, NotFound

# Java package name grammar: at least two dot-separated identifiers.
_PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


@dataclass(frozen=True)
class DesiredState:
    zone_id: str | None
    zone_name: str | None
    policy_id: str | None
    policy_version: int | None
    packages: list[str]


NO_ZONE = DesiredState(None, None, None, None, [])


def published_version(s: Session, policy_id: str | None) -> PolicyVersion | None:
    if not policy_id:
        return None
    return s.scalars(
        select(PolicyVersion).where(
            PolicyVersion.policy_id == policy_id, PolicyVersion.status == PolicyVersionStatus.PUBLISHED
        )
    ).first()


def draft_version(s: Session, policy_id: str) -> PolicyVersion | None:
    return s.scalars(
        select(PolicyVersion).where(
            PolicyVersion.policy_id == policy_id, PolicyVersion.status == PolicyVersionStatus.DRAFT
        )
    ).first()


def desired_for_zone(s: Session, zone: Zone | None) -> DesiredState:
    """Full desired package set for a zone. A zone without a published policy
    is a zone with an empty FocusTag block set, never a hard-coded list."""
    if zone is None:
        return NO_ZONE
    pv = published_version(s, zone.policy_id)
    if pv is None:
        return DesiredState(zone.id, zone.name, zone.policy_id, None, [])
    return DesiredState(zone.id, zone.name, pv.policy_id, pv.version, sorted(p.package_name for p in pv.packages))


def validate_packages(s: Session, packages: Iterable[dict | str]) -> list[dict]:
    protected = set(config_service.get(s, "protected_packages"))
    seen: set[str] = set()
    out: list[dict] = []
    for item in packages:
        if isinstance(item, str):
            name, label = item, None
        else:
            name, label = item.get("package_name", ""), item.get("display_name")
        name = (name or "").strip()
        if not _PKG_RE.match(name) or len(name) > 255:
            raise DomainError("INVALID_PACKAGE_NAME", f"'{name}' is not a valid Android package name")
        if name in protected:
            raise DomainError(
                "PROTECTED_PACKAGE",
                f"'{name}' is a protected/essential package and cannot be blocked by a zone policy",
            )
        if name in seen:
            continue
        seen.add(name)
        out.append({"package_name": name, "display_name": (label or None)})
    return out


def _snapshot(pv: PolicyVersion) -> dict:
    return {
        "policy_id": pv.policy_id,
        "version": pv.version,
        "status": pv.status,
        "packages": [p.package_name for p in pv.packages],
    }


def create_policy(
    s: Session, actor: Actor, *, name: str, packages: list[dict | str], policy_id: str | None = None,
    notes: str | None = None,
) -> Policy:
    name = name.strip()
    if not name:
        raise DomainError("INVALID_NAME", "Policy name is required")
    if policy_id and s.get(Policy, policy_id):
        raise Conflict("POLICY_EXISTS", f"Policy id '{policy_id}' already exists")
    pkgs = validate_packages(s, packages)
    pol = Policy(name=name, created_by=actor.id, **({"id": policy_id} if policy_id else {}))
    s.add(pol)
    s.flush()
    pv = PolicyVersion(policy_id=pol.id, version=1, status=PolicyVersionStatus.DRAFT, created_by=actor.id, notes=notes)
    pv.packages = [PolicyPackage(**p) for p in pkgs]
    s.add(pv)
    s.flush()
    audit.record(s, actor, "POLICY_CREATED", entity_type="policy", entity_id=pol.id, after=_snapshot(pv) | {"name": name})
    return pol


def rename_policy(s: Session, actor: Actor, policy_id: str, name: str) -> Policy:
    pol = s.get(Policy, policy_id)
    if pol is None:
        raise NotFound("POLICY_NOT_FOUND", "Policy not found")
    before = {"name": pol.name}
    pol.name = name.strip()
    audit.record(s, actor, "POLICY_RENAMED", entity_type="policy", entity_id=pol.id, before=before, after={"name": pol.name})
    return pol


def save_draft(
    s: Session, actor: Actor, policy_id: str, packages: list[dict | str], notes: str | None = None
) -> PolicyVersion:
    """Edit the draft, creating one from the published version if needed.
    Published versions are never mutated (PRD 14.1)."""
    pol = s.get(Policy, policy_id)
    if pol is None:
        raise NotFound("POLICY_NOT_FOUND", "Policy not found")
    pkgs = validate_packages(s, packages)
    pv = draft_version(s, policy_id)
    if pv is None:
        latest = max((v.version for v in pol.versions), default=0)
        pv = PolicyVersion(policy_id=policy_id, version=latest + 1, status=PolicyVersionStatus.DRAFT, created_by=actor.id)
        s.add(pv)
        s.flush()
    before = _snapshot(pv)
    pv.packages.clear()
    s.flush()
    pv.packages.extend(PolicyPackage(**p) for p in pkgs)
    pv.notes = notes
    s.flush()
    audit.record(s, actor, "POLICY_DRAFT_SAVED", entity_type="policy", entity_id=policy_id, before=before, after=_snapshot(pv))
    return pv


def discard_draft(s: Session, actor: Actor, policy_id: str) -> None:
    pv = draft_version(s, policy_id)
    if pv is None:
        raise NotFound("NO_DRAFT", "This policy has no draft")
    if pv.version == 1 and published_version(s, policy_id) is None and len(pv.policy.versions) == 1:
        raise DomainError("CANNOT_DISCARD_ONLY_VERSION", "The first draft of an unpublished policy cannot be discarded")
    snap = _snapshot(pv)
    s.delete(pv)
    audit.record(s, actor, "POLICY_DRAFT_DISCARDED", entity_type="policy", entity_id=policy_id, before=snap)


def publish(s: Session, actor: Actor, policy_id: str, reason: str | None = None) -> PolicyVersion:
    """Publish the draft as the new immutable version and push the new desired
    state to every student currently in a zone that references this policy
    (PRD 7.5: occupants do not wait for their next tap; AT-09)."""
    from . import commands  # local import: commands depends on policy

    pv = draft_version(s, policy_id)
    if pv is None:
        raise DomainError("NO_DRAFT", "There is no draft to publish")
    prev = published_version(s, policy_id)
    if prev is not None:
        prev.status = PolicyVersionStatus.ARCHIVED
        s.flush()
    pv.status = PolicyVersionStatus.PUBLISHED
    pv.published_at = utcnow()
    pv.published_by = actor.id
    s.flush()

    zone_ids = [z.id for z in s.scalars(select(Zone).where(Zone.policy_id == policy_id))]
    student_ids: list[str] = []
    if zone_ids:
        student_ids = list(
            s.scalars(
                select(PresenceSession.student_id).where(
                    PresenceSession.ended_at.is_(None), PresenceSession.zone_id.in_(zone_ids)
                )
            )
        )
    issued = 0
    for sid in student_ids:
        if commands.issue_for_student(s, sid, trigger="PUBLISH") is not None:
            issued += 1
    audit.record(
        s,
        actor,
        "POLICY_PUBLISHED",
        entity_type="policy",
        entity_id=policy_id,
        before=_snapshot(prev) if prev else None,
        after=_snapshot(pv) | {"zones": zone_ids, "affected_students": len(student_ids), "commands_issued": issued},
        reason=reason,
    )
    return pv
