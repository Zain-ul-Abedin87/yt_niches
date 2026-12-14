"""discovery_queries.video_duration (search.list videoDuration filter)

Revision ID: b7e1c2d4f9a0
Revises: 3439610a1a9e
Create Date: 2026-12-14 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7e1c2d4f9a0'
down_revision: Union[str, Sequence[str], None] = '3439610a1a9e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('discovery_queries') as batch:
        batch.add_column(sa.Column('video_duration', sa.String(length=8), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('discovery_queries') as batch:
        batch.drop_column('video_duration')
