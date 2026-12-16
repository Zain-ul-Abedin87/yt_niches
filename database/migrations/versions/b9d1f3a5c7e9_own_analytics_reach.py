"""own-channel analytics: thumbnail impressions and CTR from the YouTube Reporting API

Adds two nullable metric columns to own_analytics_rows (video_thumbnail_impressions,
video_thumbnail_impressions_ctr; NULL = not available) and the reporting job ID to
own_channel_authorizations. Nothing existing is changed; downgrade drops only these columns.

Revision ID: b9d1f3a5c7e9
Revises: a8c0e2f4b6d8
Create Date: 2026-12-16 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b9d1f3a5c7e9'
down_revision: Union[str, Sequence[str], None] = 'a8c0e2f4b6d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('own_analytics_rows') as b:
        b.add_column(sa.Column('video_thumbnail_impressions', sa.Float(), nullable=True))
        b.add_column(sa.Column('video_thumbnail_impressions_ctr', sa.Float(), nullable=True))
    with op.batch_alter_table('own_channel_authorizations') as b:
        b.add_column(sa.Column('reach_job_id', sa.String(length=128), nullable=True))
        b.add_column(sa.Column('reach_job_created_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('own_channel_authorizations') as b:
        b.drop_column('reach_job_created_at')
        b.drop_column('reach_job_id')
    with op.batch_alter_table('own_analytics_rows') as b:
        b.drop_column('video_thumbnail_impressions_ctr')
        b.drop_column('video_thumbnail_impressions')
