"""SQLModel persistence layer for cases and audit logs."""

import json
from typing import Optional
from uuid import UUID
from sqlmodel import Field, Session, SQLModel, create_engine, select
from sqlalchemy import event

from app.config import get_settings
from app.schema import CasePayload


class CaseRow(SQLModel, table=True):
    __tablename__ = "cases"

    id: str = Field(primary_key=True)
    status: str = Field(default="incoming", index=True)
    via_sms: bool = Field(default=False)
    created_at: str = Field(index=True)
    updated_at: str
    payload_json: str


class AuditRow(SQLModel, table=True):
    __tablename__ = "audit_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: str = Field(index=True)
    event_type: str
    created_at: str
    transcript: Optional[str] = None
    raw_llm_json: Optional[str] = None
    validated_json: Optional[str] = None
    provider: Optional[str] = None


class UserProfile(SQLModel, table=True):
    __tablename__ = "user_profiles"

    user_id: UUID = Field(primary_key=True)
    email: str
    portal_role: str
    status: str


_engine = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.database_url
        # Render and Heroku hand out postgres://; SQLAlchemy only accepts postgresql://
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        # SQLAlchemy 2.1 made psycopg (v3) the default driver for postgresql://, but requirements.txt
        # installs psycopg2-binary, so name the installed driver explicitly.
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        connect_args = {}
        if url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        _engine = create_engine(
            url,
            connect_args=connect_args,
            pool_pre_ping=not url.startswith("sqlite"),  # survive Supabase closing idle connections
        )
        if settings.database_url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _set_sqlite_pragma(dbapi_connection, _connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
                cursor.close()
    return _engine


def init_db() -> None:
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE cases ENABLE ROW LEVEL SECURITY")
            connection.exec_driver_sql("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
            connection.exec_driver_sql("ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY")


def save_case(case: CasePayload) -> None:
    engine = get_engine()
    payload_str = case.model_dump_json()
    with Session(engine) as session:
        existing = session.get(CaseRow, case.id)
        if existing:
            existing.status = case.status
            existing.via_sms = case.via_sms
            existing.updated_at = case.updated_at
            existing.payload_json = payload_str
            session.add(existing)
        else:
            session.add(
                CaseRow(
                    id=case.id,
                    status=case.status,
                    via_sms=case.via_sms,
                    created_at=case.created_at,
                    updated_at=case.updated_at,
                    payload_json=payload_str,
                )
            )
        session.commit()


def get_case(case_id: str) -> Optional[CasePayload]:
    engine = get_engine()
    with Session(engine) as session:
        row = session.get(CaseRow, case_id)
        if not row:
            return None
        return CasePayload.model_validate_json(row.payload_json)


def list_cases(include_closed: bool = False) -> list[CasePayload]:
    """Cases for the ER board, newest first. Closed cases are hidden unless include_closed."""
    engine = get_engine()
    with Session(engine) as session:
        query = select(CaseRow).order_by(CaseRow.created_at.desc())
        if not include_closed:
            query = query.where(CaseRow.status != "closed")
        rows = session.exec(query).all()
        return [CasePayload.model_validate_json(r.payload_json) for r in rows]


def log_audit(
    case_id: str,
    event_type: str,
    created_at: str,
    transcript: Optional[str] = None,
    raw_llm_output: Optional[str] = None,
    validated_obj: Optional[dict] = None,
    provider: Optional[str] = None,
) -> None:
    engine = get_engine()
    with Session(engine) as session:
        session.add(
            AuditRow(
                case_id=case_id,
                event_type=event_type,
                created_at=created_at,
                transcript=transcript,
                raw_llm_json=raw_llm_output,
                validated_json=json.dumps(validated_obj) if validated_obj is not None else None,
                provider=provider,
            )
        )
        session.commit()
