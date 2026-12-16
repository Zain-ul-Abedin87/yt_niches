"""The models and the Alembic migrations describe the same schema. MOCKED: a fresh file database in a temp folder.
Written after the 16 Dec gap audit found channel_tags.created_at NOT NULL in the model but nullable in the
migration your database ran."""
from __future__ import annotations


def test_models_match_migrations(tmp_path):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine

    from backend.app.migrate import upgrade_to_head
    from backend.app.models import Base
    url = f"sqlite:///{tmp_path / 'drift.db'}"
    upgrade_to_head(url)
    with create_engine(url).connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"compare_type": False})
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], diff
