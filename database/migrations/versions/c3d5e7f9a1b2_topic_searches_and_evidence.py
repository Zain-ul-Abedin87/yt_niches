"""topic_queries and topic_evidence (several searches and pinned items per topic)

Revision ID: c3d5e7f9a1b2
Revises: b7e1c2d4f9a0
Create Date: 2026-12-14 21:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d5e7f9a1b2'
down_revision: Union[str, Sequence[str], None] = 'b7e1c2d4f9a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'topic_queries',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('topic_id', sa.Integer(), nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=False),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['query_id'], ['discovery_queries.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['topic_id'], ['research_topics.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('topic_id', 'query_id', name='uq_topic_query'),
    )
    op.create_index(op.f('ix_topic_queries_topic_id'), 'topic_queries', ['topic_id'], unique=False)
    op.create_index(op.f('ix_topic_queries_query_id'), 'topic_queries', ['query_id'], unique=False)
    op.create_table(
        'topic_evidence',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('topic_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('youtube_id', sa.String(length=64), nullable=False),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['topic_id'], ['research_topics.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('topic_id', 'kind', 'youtube_id', name='uq_topic_evidence'),
    )
    op.create_index(op.f('ix_topic_evidence_topic_id'), 'topic_evidence', ['topic_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_topic_evidence_topic_id'), table_name='topic_evidence')
    op.drop_table('topic_evidence')
    op.drop_index(op.f('ix_topic_queries_query_id'), table_name='topic_queries')
    op.drop_index(op.f('ix_topic_queries_topic_id'), table_name='topic_queries')
    op.drop_table('topic_queries')
