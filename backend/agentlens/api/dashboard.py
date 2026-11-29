from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from agentlens.security import Principal, get_session, require_principal
from agentlens.services import dashboard as svc

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary")
def summary(window_days: int | None = Query(None, ge=1, le=3650), since: datetime | None = None,
            p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    return svc.summary(s, p.org_id, window_days, since)
