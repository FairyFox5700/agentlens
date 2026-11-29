"""Retention: delete traces whose end_time is older than the retention window."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agentlens.models import Trace
from agentlens.telemetry.traces import delete_traces


def purge_expired(session: Session, retention_days: int, now: datetime | None = None, org_id: str | None = None) -> int:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    q = select(Trace).where(Trace.end_time < cutoff)
    if org_id:
        q = q.where(Trace.org_id == org_id)
    rows = session.scalars(q).all()
    n = len(rows)
    delete_traces(session, list(rows))
    return n
