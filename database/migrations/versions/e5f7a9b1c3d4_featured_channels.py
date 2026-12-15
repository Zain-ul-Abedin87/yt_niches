"""featured_checks and featured_links (channels a channel's owner features; channelSections.list)

Revision ID: e5f7a9b1c3d4
Revises: d4e6f8a0b2c3
Create Date: 2026-12-15 15:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e5f7a9b1c3d4'
down_revision: Union[str, Sequence[str], None] = 'd4e6f8a0b2c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'featured_checks',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('outcome', sa.String(length=16), nullable=False),
        sa.Column('error', sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_featured_checks_channel_id'), 'featured_checks', ['channel_id'], unique=False)
    op.create_index(op.f('ix_featured_checks_checked_at'), 'featured_checks', ['checked_at'], unique=False)
    op.create_table(
        'featured_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('check_id', sa.Integer(), nullable=False),
        sa.Column('youtube_channel_id', sa.String(length=64), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['check_id'], ['featured_checks.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('check_id', 'youtube_channel_id', name='uq_featured_link'),
    )
    op.create_index(op.f('ix_featured_links_check_id'), 'featured_links', ['check_id'], unique=False)
    op.create_index(op.f('ix_featured_links_youtube_channel_id'), 'featured_links', ['youtube_channel_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_featured_links_youtube_channel_id'), table_name='featured_links')
    op.drop_index(op.f('ix_featured_links_check_id'), table_name='featured_links')
    op.drop_table('featured_links')
    op.drop_index(op.f('ix_featured_checks_checked_at'), table_name='featured_checks')
    op.drop_index(op.f('ix_featured_checks_channel_id'), table_name='featured_checks')
    op.drop_table('featured_checks')
