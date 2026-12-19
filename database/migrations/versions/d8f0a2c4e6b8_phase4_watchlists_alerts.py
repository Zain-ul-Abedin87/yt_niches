"""phase 4: watch items, daily idea picks, alert scope and dedupe columns

Revision ID: d8f0a2c4e6b8
Revises: c6e8a0b2d4f6
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa

revision = "d8f0a2c4e6b8"
down_revision = "c6e8a0b2d4f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "watch_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("research_groups.id", ondelete="CASCADE"), nullable=True),
        sa.Column("group_key", sa.String(64), nullable=False),
        sa.Column("owned_channel_id", sa.Integer(), sa.ForeignKey("channels.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("label", sa.String(256), nullable=False),
        sa.Column("target_key", sa.String(256), nullable=False),
        sa.Column("channel_id", sa.Integer(), sa.ForeignKey("channels.id", ondelete="CASCADE"), nullable=True),
        sa.Column("query_id", sa.Integer(), sa.ForeignKey("discovery_queries.id", ondelete="SET NULL"), nullable=True),
        sa.Column("niche_slug", sa.String(96), nullable=True),
        sa.Column("schedule", sa.String(16), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False),
        sa.Column("last_new_results", sa.Integer(), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("group_key", "kind", "target_key", name="uq_watch_target"),
    )
    op.create_index("ix_watch_items_group_id", "watch_items", ["group_id"])
    op.create_table(
        "daily_idea_picks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("group_key", sa.String(64), nullable=False),
        sa.Column("channel_key", sa.String(32), nullable=False),
        sa.Column("topic_key", sa.String(200), nullable=False),
        sa.Column("topic", sa.String(256), nullable=False),
        sa.Column("source_input", sa.String(300), nullable=True),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("opportunity_id", sa.Integer(), sa.ForeignKey("opportunities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("day", "group_key", "channel_key", "topic_key", name="uq_daily_pick"),
    )
    op.create_index("ix_daily_idea_picks_day", "daily_idea_picks", ["day"])
    with op.batch_alter_table("alerts") as b:
        b.add_column(sa.Column("dedupe_key", sa.String(200), nullable=True))
        b.add_column(sa.Column("category", sa.String(24), nullable=True))
        b.add_column(sa.Column("group_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("owned_channel_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("watch_item_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("link", sa.String(512), nullable=True))
        b.add_column(sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True))
        b.create_unique_constraint("uq_alerts_dedupe_key", ["dedupe_key"])
        b.create_index("ix_alerts_category", ["category"])
        b.create_index("ix_alerts_group_id", ["group_id"])
        b.create_foreign_key("fk_alerts_group_id", "research_groups", ["group_id"], ["id"], ondelete="CASCADE")
        b.create_foreign_key("fk_alerts_watch_item_id", "watch_items", ["watch_item_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("alerts") as b:
        b.drop_constraint("fk_alerts_watch_item_id", type_="foreignkey")
        b.drop_constraint("fk_alerts_group_id", type_="foreignkey")
        b.drop_index("ix_alerts_group_id")
        b.drop_index("ix_alerts_category")
        b.drop_constraint("uq_alerts_dedupe_key", type_="unique")
        for col in ("dismissed_at", "link", "watch_item_id", "owned_channel_id", "group_id", "category", "dedupe_key"):
            b.drop_column(col)
    op.drop_index("ix_daily_idea_picks_day", "daily_idea_picks")
    op.drop_table("daily_idea_picks")
    op.drop_index("ix_watch_items_group_id", "watch_items")
    op.drop_table("watch_items")
