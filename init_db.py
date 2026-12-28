from sqlalchemy import text

from db import engine, metadata

metadata.create_all(engine)
# with engine.begin() as conn:  # upgrade a table created by an earlier version
#     conn.execute(text("ALTER TABLE webhook_events ADD COLUMN IF NOT EXISTS "
#                       "run_version INTEGER NOT NULL DEFAULT 0"))
print("Tables ready")
