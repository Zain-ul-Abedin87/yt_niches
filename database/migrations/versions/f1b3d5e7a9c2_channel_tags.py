"""channel tags: owner's free-form tags per research group

Revision ID: f1b3d5e7a9c2
Revises: e7a9c1d3f5b7
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = "f1b3d5e7a9c2"
down_revision = "e7a9c1d3f5b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "channel_tags",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("channel_id", sa.Integer(), sa.ForeignKey("channels.id", ondelete="CASCADE"), nullable=False),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("research_groups.id", ondelete="CASCADE"), nullable=True),
        sa.Column("tag", sa.String(48), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("channel_id", "group_id", "tag", name="uq_channel_group_tag"),
    )
    op.create_index("ix_channel_tags_channel_id", "channel_tags", ["channel_id"])
    op.create_index("ix_channel_tags_group_id", "channel_tags", ["group_id"])


def downgrade() -> None:
    op.drop_index("ix_channel_tags_group_id", table_name="channel_tags")
    op.drop_index("ix_channel_tags_channel_id", table_name="channel_tags")
    op.drop_table("channel_tags")
