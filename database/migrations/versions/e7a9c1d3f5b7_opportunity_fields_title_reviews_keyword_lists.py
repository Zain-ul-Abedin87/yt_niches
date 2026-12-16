"""master execution prompt (16 Dec 2026): 12-part opportunities, opportunity history, title reviews, keyword lists

Adds nullable columns to opportunities (target_audience, search_intent, content_gap, content_angle,
market_relevance, evidence_limitations, saved_brief_id) and four new tables: opportunity_events (history),
saved_title_reviews (owner's approve/reject/used, feedback and published video ID per title idea),
keyword_lists and keyword_list_items (saved keyword lists with the owner's kind/cluster/intent labels).
Nothing existing is changed or deleted; downgrade drops only what this revision adds.

Revision ID: e7a9c1d3f5b7
Revises: d4f6a8c0e2b3
Create Date: 2026-12-16 23:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e7a9c1d3f5b7'
down_revision: Union[str, Sequence[str], None] = 'd4f6a8c0e2b3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OPP_COLUMNS = ('target_audience', 'search_intent', 'content_gap', 'content_angle', 'market_relevance',
                'evidence_limitations', 'saved_brief_id')


def upgrade() -> None:
    with op.batch_alter_table('opportunities') as b:
        b.add_column(sa.Column('target_audience', sa.Text(), nullable=True))
        b.add_column(sa.Column('search_intent', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('content_gap', sa.Text(), nullable=True))
        b.add_column(sa.Column('content_angle', sa.Text(), nullable=True))
        b.add_column(sa.Column('market_relevance', sa.Text(), nullable=True))
        b.add_column(sa.Column('evidence_limitations', sa.Text(), nullable=True))
        b.add_column(sa.Column('saved_brief_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_opportunities_saved_brief', 'saved_briefs', ['saved_brief_id'], ['id'],
                             ondelete='SET NULL')
    op.create_table(
        'opportunity_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('opportunity_id', sa.Integer(), sa.ForeignKey('opportunities.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('field', sa.String(length=32), nullable=False),
        sa.Column('old_value', sa.Text(), nullable=True),
        sa.Column('new_value', sa.Text(), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('changed_by', sa.String(length=16), nullable=False),
        sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_opportunity_events_opportunity_id', 'opportunity_events', ['opportunity_id'])
    op.create_table(
        'saved_title_reviews',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('saved_brief_id', sa.Integer(), sa.ForeignKey('saved_briefs.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('title_index', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('feedback', sa.Text(), nullable=True),
        sa.Column('published_video_id', sa.String(length=32), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('saved_brief_id', 'title_index', name='uq_title_review'),
    )
    op.create_index('ix_saved_title_reviews_saved_brief_id', 'saved_title_reviews', ['saved_brief_id'])
    op.create_table(
        'keyword_lists',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=128), nullable=False),
        sa.Column('group_id', sa.Integer(), sa.ForeignKey('research_groups.id', ondelete='SET NULL'), nullable=True),
        sa.Column('region_code', sa.String(length=8), nullable=True),
        sa.Column('language', sa.String(length=16), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('name', name='uq_keyword_list_name'),
    )
    op.create_index('ix_keyword_lists_group_id', 'keyword_lists', ['group_id'])
    op.create_table(
        'keyword_list_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('list_id', sa.Integer(), sa.ForeignKey('keyword_lists.id', ondelete='CASCADE'), nullable=False),
        sa.Column('phrase', sa.String(length=256), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('cluster', sa.String(length=64), nullable=True),
        sa.Column('search_intent', sa.String(length=32), nullable=False),
        sa.Column('source', sa.String(length=128), nullable=True),
        sa.Column('note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('list_id', 'phrase', name='uq_keyword_list_phrase'),
    )
    op.create_index('ix_keyword_list_items_list_id', 'keyword_list_items', ['list_id'])


def downgrade() -> None:
    op.drop_index('ix_keyword_list_items_list_id', table_name='keyword_list_items')
    op.drop_table('keyword_list_items')
    op.drop_index('ix_keyword_lists_group_id', table_name='keyword_lists')
    op.drop_table('keyword_lists')
    op.drop_index('ix_saved_title_reviews_saved_brief_id', table_name='saved_title_reviews')
    op.drop_table('saved_title_reviews')
    op.drop_index('ix_opportunity_events_opportunity_id', table_name='opportunity_events')
    op.drop_table('opportunity_events')
    with op.batch_alter_table('opportunities') as b:
        b.drop_constraint('fk_opportunities_saved_brief', type_='foreignkey')
        for c in reversed(_OPP_COLUMNS):
            b.drop_column(c)
