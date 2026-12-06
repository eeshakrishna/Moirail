"""
One-off migration: switch the story_id foreign keys to ON DELETE CASCADE.

Tables created before orm.py had ondelete="CASCADE" keep their old
constraints, because create_all() never alters existing tables. This rewrites
them in place without losing data. Safe to re-run: it skips constraints that
already cascade.

Usage (from backend/):  python scripts/add_cascade_fks.py
"""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

CHILD_TABLES = ["entities", "entity_relationships", "style_profiles"]

FIND_FK = text("""
    SELECT c.conname, c.confdeltype
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_class r ON r.oid = c.confrelid
    WHERE c.contype = 'f' AND t.relname = :table AND r.relname = 'stories'
""")


def main():
    engine = create_engine(os.environ["DATABASE_URL"])
    with engine.begin() as conn:
        for table in CHILD_TABLES:
            rows = conn.execute(FIND_FK, {"table": table}).fetchall()
            if not rows:
                print(f"{table}: no FK to stories (table missing?), skipping")
                continue
            for name, deltype in rows:
                if deltype == "c":
                    print(f"{table}.{name}: already CASCADE")
                    continue
                conn.execute(text(f'ALTER TABLE {table} DROP CONSTRAINT "{name}"'))
                conn.execute(text(
                    f'ALTER TABLE {table} ADD CONSTRAINT "{name}" '
                    f'FOREIGN KEY (story_id) REFERENCES stories(id) ON DELETE CASCADE'
                ))
                print(f"{table}.{name}: now CASCADE")


if __name__ == "__main__":
    main()
