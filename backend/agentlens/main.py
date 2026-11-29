"""FastAPI application factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from agentlens.config import Settings
from agentlens.db import init_db, make_engine, make_session_factory
from agentlens.errors import install_error_handlers
from agentlens.security import create_organization_with_key

log = logging.getLogger("agentlens")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        init_db(engine)
        if settings.bootstrap_org and settings.bootstrap_api_key:
            with session_factory() as s:
                create_organization_with_key(s, settings.bootstrap_org, settings.bootstrap_api_key)
                s.commit()
        yield

    app = FastAPI(title="AgentLens", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
    install_error_handlers(app)

    @app.get("/healthz", tags=["ops"])
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["ops"])
    def readyz() -> dict[str, str]:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok", "execution_mode": settings.execution_mode}

    from agentlens.api import (
        alerts,
        applications,
        dashboard,
        datasets,
        demo,
        evaluators,
        experiments,
        regressions,
        traces,
    )

    for module in (datasets, applications, experiments, evaluators, regressions, traces, dashboard, alerts, demo):
        app.include_router(module.router)
    return app
