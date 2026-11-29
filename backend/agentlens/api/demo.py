from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agentlens.models import Dataset
from agentlens.schemas import CaseIn
from agentlens.security import Principal, audit, get_session, require_principal
from agentlens.seed import SEED_FILES, load_seed
from agentlens.services import datasets as svc

router = APIRouter(prefix="/api/demo", tags=["demo"])
NAMES = {"llm": "demo-llm-basic", "rag": "demo-rag-support", "agent": "demo-agent-workflows"}
DESCRIPTIONS = {"llm": "Synthetic basic-LLM cases (seeded_demo)", "rag": "Synthetic RAG cases with embedded corpora (seeded_demo)",
                "agent": "Synthetic agentic business-workflow cases (seeded_demo)"}


def seed_org(s: Session, org_id: str) -> list[Dataset]:
    out = []
    for kind, file in SEED_FILES.items():
        ds = s.scalar(select(Dataset).where(Dataset.org_id == org_id, Dataset.name == NAMES[kind]))
        if ds is None:
            ds, _ = svc.create_dataset(s, org_id, name=NAMES[kind], description=DESCRIPTIONS[kind], application_type=kind,
                                       cases=[CaseIn(**c) for c in load_seed(file)], source="seeded_demo",
                                       note="seeded_demo corpus")
        out.append(ds)
    return out


@router.post("/seed")
def seed(p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    datasets = seed_org(s, p.org_id)
    audit(s, p, "demo.seed", "dataset", "demo", count=len(datasets))
    s.commit()
    outs = [svc.dataset_out(s, d) for d in datasets]
    return {"source": "seeded_demo", "datasets": outs, "total_cases": sum(d["case_count"] for d in outs),
            "note": "All data created by this endpoint is synthetic and labeled seeded_demo."}


@router.get("/status")
def status(p: Principal = Depends(require_principal), s: Session = Depends(get_session)):
    n = s.scalar(select(func.count()).select_from(Dataset).where(Dataset.org_id == p.org_id, Dataset.source == "seeded_demo")) or 0
    return {"seeded": n > 0, "datasets": n, "source": "seeded_demo" if n else "empty"}
