from sqlalchemy import (BigInteger, CheckConstraint, Column, DateTime, Integer,
                        MetaData, String, Table, UniqueConstraint, create_engine,
                        func, or_, select, update)
                    
import config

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


with engine.begin() as conn:
    # query = (select(events).where(events.c.id == 98))
    # print(conn.execute(query).first())


    query = (update(events).where(events.c.id == 98)
             .values(status="failed"))
    conn.execute(query)

   

