"""audit fixes (16 Dec 2026): saved-brief evidence checks, keyword evidence, opportunities

Adds nullable columns to saved_briefs: evidence_fingerprint (the evidence the saver read), evidence_check_json
(warnings found at save time, and expiry after 30 days), insufficient_evidence_reason, and complete (false when
fewer than seven titles were saved with a stated reason). Existing briefs keep complete = true (they were saved
with seven titles). New tables keyword_evidence (owner-recorded keyword/market evidence, labelled by source type)
and opportunities (problem -> evidence -> coverage -> proposed video). Nothing existing is changed or deleted;
downgrade drops only what this revision adds.

Revision ID: d4f6a8c0e2b3
Revises: c2e4a6b8d0f1
Create Date: 2026-12-16 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4f6a8c0e2b3'
down_revision: Union[str, Sequence[str], None] = 'c2e4a6b8d0f1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('saved_briefs') as b:
        b.add_column(sa.Column('evidence_fingerprint', sa.String(length=64), nullable=True))
        b.add_column(sa.Column('evidence_check_json', sa.Text(), nullable=True))
        b.add_column(sa.Column('insufficient_evidence_reason', sa.Text(), nullable=True))
        b.add_column(sa.Column('complete', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        'keyword_evidence',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('phrase', sa.String(length=256), nullable=False),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('research_groups.id', ondelete='SET NULL'), nullable=True),
        sa.Column('region_code', sa.String(length=8), nullable=True),
        sa.Column('language', sa.String(length=16), nullable=True),
        sa.Column('source_type', sa.String(length=32), nullable=False),
        sa.Column('source_name', sa.String(length=128), nullable=True),
        sa.Column('observation', sa.Text(), nullable=False),
        sa.Column('value_text', sa.String(length=128), nullable=True),
        sa.Column('search_intent', sa.String(length=32), nullable=False),
        sa.Column('source_url', sa.String(length=1024), nullable=True),
        sa.Column('observed_on', sa.Date(), nullable=False),
        sa.Column('created_by', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_keyword_evidence_phrase', 'keyword_evidence', ['phrase'])
    op.create_index('ix_keyword_evidence_group_id', 'keyword_evidence', ['group_id'])
    op.create_table(
        'opportunities',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('research_groups.id', ondelete='SET NULL'), nullable=True),
        sa.Column('topic_id', sa.Integer(), sa.ForeignKey('research_topics.id', ondelete='SET NULL'), nullable=True),
        sa.Column('problem_note_id', sa.Integer(), sa.ForeignKey('research_notes.id', ondelete='SET NULL'), nullable=True),
        sa.Column('title', sa.String(length=256), nullable=False),
        sa.Column('audience_problem', sa.Text(), nullable=True),
        sa.Column('evidence_json', sa.Text(), nullable=False),
        sa.Column('competitor_coverage', sa.Text(), nullable=True),
        sa.Column('owned_coverage', sa.Text(), nullable=True),
        sa.Column('hypothesis', sa.Text(), nullable=True),
        sa.Column('recommendation', sa.Text(), nullable=True),
        sa.Column('target_channel_id', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('owner_note', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_opportunities_group_id', 'opportunities', ['group_id'])
    op.create_index('ix_opportunities_topic_id', 'opportunities', ['topic_id'])


def downgrade() -> None:
    op.drop_index('ix_opportunities_topic_id', table_name='opportunities')
    op.drop_index('ix_opportunities_group_id', table_name='opportunities')
    op.drop_table('opportunities')
    op.drop_index('ix_keyword_evidence_group_id', table_name='keyword_evidence')
    op.drop_index('ix_keyword_evidence_phrase', table_name='keyword_evidence')
    op.drop_table('keyword_evidence')
    with op.batch_alter_table('saved_briefs') as b:
        b.drop_column('complete')
        b.drop_column('insufficient_evidence_reason')
        b.drop_column('evidence_check_json')
        b.drop_column('evidence_fingerprint')
