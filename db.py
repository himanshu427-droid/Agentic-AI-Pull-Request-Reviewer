from datetime import timedelta

from sqlalchemy import (BigInteger, CheckConstraint, Column, DateTime, Integer,
                        MetaData, String, Table, UniqueConstraint, create_engine,
                        func, or_, select, update)
from sqlalchemy.dialects.postgresql import insert

import config


RUN_LEASE = timedelta(seconds=330)
PENDING_LEASE = timedelta(seconds=60)
QUEUED_LEASE = timedelta(minutes=20)

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
metadata = MetaData()


events = Table(
    "webhook_events", metadata,
    Column("id", BigInteger, primary_key=True),
    Column("delivery_id", String, nullable=False, unique=True),
    Column("installation_id", BigInteger, nullable=False),
    Column("repo", String, nullable=False),
    Column("pr_number", Integer, nullable=False),
    Column("head_sha", String(64), nullable=False),
    Column("status", String(10), nullable=False, server_default="pending"),
    Column("run_version", Integer, nullable=False, server_default="0"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False,
           server_default=func.now(), onupdate=func.now()),
    UniqueConstraint("repo", "pr_number", "head_sha"),
    CheckConstraint("status IN ('pending','queued','running','done','failed')"),
)



def insert_event(**values) -> tuple[int, bool]:
    """Return (id, is_new). The caller that inserts a row owns its publication."""
    with engine.begin() as conn:
        new_id = conn.scalar(
            insert(events).values(**values).on_conflict_do_nothing().returning(events.c.id))
        if new_id:
            return new_id, True
        return conn.scalar(select(events.c.id).where(or_(
            events.c.delivery_id == values["delivery_id"],
            (events.c.repo == values["repo"])
            & (events.c.pr_number == values["pr_number"])
            & (events.c.head_sha == values["head_sha"]),
        )).limit(1)), False


def _stale(status: str, lease: timedelta):
    return (events.c.status == status) & (events.c.updated_at < func.now() - lease)


def _claim(event_id: int, condition, new_status: str, **changes):
    """One UPDATE, so only one caller can win. Returns the row, or None."""
    query = (update(events).where(events.c.id == event_id, condition)
             .values(status=new_status, updated_at=func.now(), **changes).returning(*events.c))
    with engine.begin() as conn:
        return conn.execute(query).first()


def claim_for_enqueue(event_id: int) -> bool:
    """Take over a failed or abandoned event in order to publish it again."""
    condition = or_(events.c.status == "failed",
                    _stale("pending", PENDING_LEASE),
                    _stale("queued", QUEUED_LEASE),
                    _stale("running", RUN_LEASE))
    return _claim(event_id, condition, "pending") is not None



def claim_for_run(event_id: int):
    condition = or_(events.c.status.in_(("pending", "queued")),
                    _stale("running", RUN_LEASE))
    return _claim(event_id, condition, "running", run_version=events.c.run_version + 1)



def finish_run(event_id: int, run_version: int, status: str) -> bool:
    """Only the worker holding the latest claim may change a running row."""
    condition = (events.c.status == "running") & (events.c.run_version == run_version)
    return _claim(event_id, condition, status) is not None



def get_event(event_id: int):
    with engine.connect() as conn:
        return conn.execute(select(events).where(events.c.id == event_id)).first()



def set_status(event_id: int, status: str, only_if: tuple[str, ...]) -> None:
    query = (update(events).where(events.c.id == event_id, events.c.status.in_(only_if))
             .values(status=status))
    with engine.begin() as conn:
        conn.execute(query)
