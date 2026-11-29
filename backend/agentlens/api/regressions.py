from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from agentlens.errors import not_found
from agentlens.models import RegressionReport
from agentlens.security import Principal, get_session, require_principal
from agentlens.services import regressions as svc

router = APIRouter(prefix="/api/regressions", tags=["regressions"])


@router.get("")
def list_reports(verdict: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                 p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    rows, total = svc.list_reports(s, p.org_id, verdict, limit, offset)
    return {"items": [svc.report_out(r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{report_id}")
def get(report_id: str, p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    r = s.scalar(select(RegressionReport).where(RegressionReport.id == report_id, RegressionReport.org_id == p.org_id))
    if r is None:
        raise not_found("regression report")
    return svc.report_out(r, full=True)
