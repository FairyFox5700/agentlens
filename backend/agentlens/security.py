"""API-key authentication and tenant scoping."""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentlens.errors import ApiError
from agentlens.models import ApiKey, AuditEvent, Organization


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def create_organization_with_key(session: Session, name: str, key: str | None = None) -> tuple[Organization, str]:
    org = session.scalar(select(Organization).where(Organization.name == name))
    if org is None:
        org = Organization(name=name)
        session.add(org)
        session.flush()
    key = key or "al_" + secrets.token_urlsafe(32)
    if session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(key))) is None:
        session.add(ApiKey(org_id=org.id, key_hash=hash_key(key), prefix=key[:8]))
        session.flush()
    return org, key


@dataclass(frozen=True)
class Principal:
    org_id: str
    api_key_id: str


def get_session(request: Request):  # type: ignore[no-untyped-def]
    with request.app.state.session_factory() as session:
        yield session


def require_principal(request: Request, session: Session = Depends(get_session)) -> Principal:
    key = request.headers.get("x-api-key")
    if not key:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    if not key:
        raise ApiError(401, "unauthorized", "missing API key (X-API-Key header or Bearer token)")
    row = session.scalar(select(ApiKey).where(ApiKey.key_hash == hash_key(key), ApiKey.revoked.is_(False)))
    if row is None:
        raise ApiError(401, "unauthorized", "invalid or revoked API key")
    return Principal(org_id=row.org_id, api_key_id=row.id)


def audit(session: Session, p: Principal, action: str, entity_type: str, entity_id: str, **details: object) -> None:
    session.flush()  # ensure ids of just-added entities are assigned
    session.add(AuditEvent(org_id=p.org_id, api_key_id=p.api_key_id, action=action, entity_type=entity_type,
                           entity_id=entity_id, details=dict(details)))
