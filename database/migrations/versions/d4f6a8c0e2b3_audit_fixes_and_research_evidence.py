"""audit fixes (16 Dec 2026): saved-brief evidence checks

Adds nullable columns to saved_briefs: evidence_fingerprint (the evidence the saver read), evidence_check_json
(warnings found at save time, and expiry after 30 days), insufficient_evidence_reason, and complete (false when
fewer than seven titles were saved with a stated reason). Existing briefs keep complete = true (they were saved
with seven titles). Nothing existing is changed or deleted; downgrade drops only these columns.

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


def downgrade() -> None:
    with op.batch_alter_table('saved_briefs') as b:
        b.drop_column('complete')
        b.drop_column('insufficient_evidence_reason')
        b.drop_column('evidence_check_json')
        b.drop_column('evidence_fingerprint')
