"""opportunity creative: the complete AI-written idea a creator saved (their own creative content)

Revision ID: c6e8a0b2d4f6
Revises: b4d6f8a0c2e3
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa

revision = "c6e8a0b2d4f6"
down_revision = "b4d6f8a0c2e3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("opportunities") as b:
        b.add_column(sa.Column("creative_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("opportunities") as b:
        b.drop_column("creative_json")
