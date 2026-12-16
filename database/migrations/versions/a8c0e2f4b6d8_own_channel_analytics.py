"""own-channel analytics: private authorization state, fetch runs and raw report rows

Private YouTube Analytics API data (OAuth, Authorized Data) about the owner's own channels.
Only adds three new tables; nothing existing is changed. Downgrade drops only these tables.
OAuth tokens are never stored in the database (data/oauth/<channel_id>.json instead).

Revision ID: a8c0e2f4b6d8
Revises: f7b9c1d3e5a7
Create Date: 2026-12-16 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8c0e2f4b6d8'
down_revision: Union[str, Sequence[str], None] = 'f7b9c1d3e5a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

METRICS = ("views", "estimated_minutes_watched", "average_view_duration", "average_view_percentage",
           "subscribers_gained", "subscribers_lost", "audience_watch_ratio", "relative_retention_performance")


def upgrade() -> None:
    op.create_table(
        'own_channel_authorizations',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('youtube_channel_id', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('scopes', sa.String(length=512), nullable=True),
        sa.Column('token_protection', sa.String(length=16), nullable=True),
        sa.Column('authorized_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_attempt_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_own_channel_authorizations_youtube_channel_id'), 'own_channel_authorizations',
                    ['youtube_channel_id'], unique=True)
    op.create_table(
        'own_analytics_runs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('youtube_channel_id', sa.String(length=64), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('reports_json', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_own_analytics_runs_youtube_channel_id'), 'own_analytics_runs',
                    ['youtube_channel_id'], unique=False)
    op.create_index(op.f('ix_own_analytics_runs_started_at'), 'own_analytics_runs', ['started_at'], unique=False)
    op.create_table(
        'own_analytics_rows',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.Integer(), nullable=False),
        sa.Column('youtube_channel_id', sa.String(length=64), nullable=False),
        sa.Column('report', sa.String(length=32), nullable=False),
        sa.Column('dim_value', sa.String(length=256), nullable=True),
        sa.Column('dim2_value', sa.String(length=64), nullable=True),
        *[sa.Column(m, sa.Float(), nullable=True) for m in METRICS],
        sa.ForeignKeyConstraint(['run_id'], ['own_analytics_runs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_own_analytics_rows_run_id'), 'own_analytics_rows', ['run_id'], unique=False)
    op.create_index(op.f('ix_own_analytics_rows_youtube_channel_id'), 'own_analytics_rows',
                    ['youtube_channel_id'], unique=False)
    op.create_index('ix_own_rows_run_report', 'own_analytics_rows', ['run_id', 'report'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_own_rows_run_report', table_name='own_analytics_rows')
    op.drop_index(op.f('ix_own_analytics_rows_youtube_channel_id'), table_name='own_analytics_rows')
    op.drop_index(op.f('ix_own_analytics_rows_run_id'), table_name='own_analytics_rows')
    op.drop_table('own_analytics_rows')
    op.drop_index(op.f('ix_own_analytics_runs_started_at'), table_name='own_analytics_runs')
    op.drop_index(op.f('ix_own_analytics_runs_youtube_channel_id'), table_name='own_analytics_runs')
    op.drop_table('own_analytics_runs')
    op.drop_index(op.f('ix_own_channel_authorizations_youtube_channel_id'), table_name='own_channel_authorizations')
    op.drop_table('own_channel_authorizations')
