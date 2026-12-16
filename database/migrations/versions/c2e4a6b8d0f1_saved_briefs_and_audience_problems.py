"""saved research briefs and owner-recorded audience problems

Adds the saved_briefs table (owner's research records: report text, seven title ideas, cited evidence IDs
with their URLs) and a nullable match_words column on research_notes (the owner's own words for the
coverage check of an audience-problem note). Nothing existing is changed; downgrade drops only these.

Revision ID: c2e4a6b8d0f1
Revises: b9d1f3a5c7e9
Create Date: 2026-12-16 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c2e4a6b8d0f1'
down_revision: Union[str, Sequence[str], None] = 'b9d1f3a5c7e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('research_notes') as b:
        b.add_column(sa.Column('match_words', sa.String(length=256), nullable=True))
    op.create_table(
        'saved_briefs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('topic_id', sa.Integer(), sa.ForeignKey('research_topics.id', ondelete='SET NULL'), nullable=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('research_groups.id', ondelete='SET NULL'), nullable=True),
        sa.Column('topic_title', sa.String(length=256), nullable=False),
        sa.Column('target_channel_id', sa.String(length=64), nullable=True),
        sa.Column('report_markdown', sa.Text(), nullable=False),
        sa.Column('titles_json', sa.Text(), nullable=False),
        sa.Column('evidence_json', sa.Text(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('owner_note', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_saved_briefs_topic_id', 'saved_briefs', ['topic_id'])
    op.create_index('ix_saved_briefs_group_id', 'saved_briefs', ['group_id'])


def downgrade() -> None:
    op.drop_index('ix_saved_briefs_group_id', table_name='saved_briefs')
    op.drop_index('ix_saved_briefs_topic_id', table_name='saved_briefs')
    op.drop_table('saved_briefs')
    with op.batch_alter_table('research_notes') as b:
        b.drop_column('match_words')
