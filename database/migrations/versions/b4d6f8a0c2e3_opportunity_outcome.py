"""opportunity outcome: link a saved video idea to the video that was published from it

Revision ID: b4d6f8a0c2e3
Revises: a2c4e6f8b0d1
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa

revision = "b4d6f8a0c2e3"
down_revision = "a2c4e6f8b0d1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("opportunities") as b:
        b.add_column(sa.Column("published_video_id", sa.String(16), nullable=True))
        b.add_column(sa.Column("published_linked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("opportunities") as b:
        b.drop_column("published_linked_at")
        b.drop_column("published_video_id")
