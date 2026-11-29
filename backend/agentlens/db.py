"""Engine/session setup and DB-enforced immutability triggers (SQLite + PostgreSQL)."""
from __future__ import annotations

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from agentlens.models import Base

IMMUTABLE_TABLES = ("dataset_versions", "test_cases")


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _):  # type: ignore[no-untyped-def]
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def install_immutability(engine: Engine) -> None:
    with engine.begin() as conn:
        if engine.dialect.name == "sqlite":
            for t in IMMUTABLE_TABLES:
                for op in ("UPDATE", "DELETE"):
                    conn.execute(text(
                        f"CREATE TRIGGER IF NOT EXISTS {t}_no_{op.lower()} BEFORE {op} ON {t} "
                        f"BEGIN SELECT RAISE(ABORT, '{t} are immutable: create a new dataset version'); END"))
        elif engine.dialect.name == "postgresql":
            conn.execute(text(
                "CREATE OR REPLACE FUNCTION agentlens_immutable() RETURNS trigger AS $$ BEGIN "
                "RAISE EXCEPTION '% is immutable: create a new dataset version', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql"))
            for t in IMMUTABLE_TABLES:
                conn.execute(text(f"DROP TRIGGER IF EXISTS {t}_immutable ON {t}"))
                conn.execute(text(
                    f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} "
                    "FOR EACH ROW EXECUTE FUNCTION agentlens_immutable()"))


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    install_immutability(engine)
