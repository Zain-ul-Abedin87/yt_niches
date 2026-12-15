"""comment_fetches and audience_questions (comments containing a question mark, 30-day rule)

Revision ID: d4e6f8a0b2c3
Revises: c3d5e7f9a1b2
Create Date: 2026-12-15 13:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e6f8a0b2c3'
down_revision: Union[str, Sequence[str], None] = 'c3d5e7f9a1b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'comment_fetches',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('youtube_video_id', sa.String(length=32), nullable=False),
        sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('outcome', sa.String(length=16), nullable=False),
        sa.Column('error', sa.String(length=512), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_comment_fetches_youtube_video_id'), 'comment_fetches', ['youtube_video_id'], unique=False)
    op.create_index(op.f('ix_comment_fetches_fetched_at'), 'comment_fetches', ['fetched_at'], unique=False)
    op.create_table(
        'audience_questions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('fetch_id', sa.Integer(), nullable=False),
        sa.Column('youtube_video_id', sa.String(length=32), nullable=False),
        sa.Column('youtube_comment_id', sa.String(length=128), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('like_count', sa.BigInteger(), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['fetch_id'], ['comment_fetches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('fetch_id', 'youtube_comment_id', name='uq_audience_question'),
    )
    op.create_index(op.f('ix_audience_questions_fetch_id'), 'audience_questions', ['fetch_id'], unique=False)
    op.create_index(op.f('ix_audience_questions_youtube_video_id'), 'audience_questions', ['youtube_video_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_audience_questions_youtube_video_id'), table_name='audience_questions')
    op.drop_index(op.f('ix_audience_questions_fetch_id'), table_name='audience_questions')
    op.drop_table('audience_questions')
    op.drop_index(op.f('ix_comment_fetches_fetched_at'), table_name='comment_fetches')
    op.drop_index(op.f('ix_comment_fetches_youtube_video_id'), table_name='comment_fetches')
    op.drop_table('comment_fetches')
