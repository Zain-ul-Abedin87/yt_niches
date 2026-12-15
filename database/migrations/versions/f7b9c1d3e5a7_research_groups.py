"""research groups, explicit channel-group links, discovery history, review history and labels

Phase 2 (2026-12-15). Non-destructive: only adds tables and nullable columns, then fills
them from what the database already records. Nothing existing is changed or deleted.
Downgrade removes only what this revision added.

Revision ID: f7b9c1d3e5a7
Revises: e5f7a9b1c3d4
Create Date: 2026-12-15 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f7b9c1d3e5a7'
down_revision: Union[str, Sequence[str], None] = 'e5f7a9b1c3d4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GROUPS = (
    ("firearms-survival", "Firearms / Survival",
     "Firearms, handguns, rifles, airguns, crossbows, survival equipment, bushcraft and outdoor survival. "
     "Owned channels: Survival Pulse Zone and The Survival Legacy."),
    ("technology", "Technology",
     "AI, AI tools, software development, programming, mobile apps, consumer tech and tech products. "
     "Owned channel: FuturesTech."),
)
# Niche names (lower case) the owner used before groups existed.
NICHE_TO_GROUP = {
    "firearms-survival": "firearms-survival", "firearms": "firearms-survival", "survival": "firearms-survival",
    "bushcraft": "firearms-survival", "technology": "technology", "tech": "technology",
}
# The owner's three channels (config/channel_profiles.json, owner's brief 2026-12-15).
OWNED_IDS = {
    "UC3mTsRpmU2NX3nlN2x1ojSA": "firearms-survival",  # Survival Pulse Zone
    "UCjEnj2fYaflPDtcA5ZY-Rew": "firearms-survival",  # The Survival Legacy
    "UCz_Myes574ihap2wmMDd45Q": "technology",         # FuturesTech
}
REL_ROLE = {"direct_competitor": "competitor", "niche_competitor": "competitor",
            "emerging_competitor": "competitor", "creative_reference": "reference",
            "thumbnail_reference": "reference", "inspiration": "reference"}
CLASS_ROLE = REL_ROLE

GROUP_FK_TABLES = ("niches", "discovery_queries", "research_topics")


def upgrade() -> None:
    op.create_table(
        'research_groups',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('slug', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=128), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_by', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_research_groups_slug'), 'research_groups', ['slug'], unique=True)

    op.create_table(
        'channel_group_links',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('group_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('approved_by', sa.String(length=16), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['group_id'], ['research_groups.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('channel_id', 'group_id', name='uq_channel_group'),
    )
    op.create_index(op.f('ix_channel_group_links_channel_id'), 'channel_group_links', ['channel_id'])
    op.create_index(op.f('ix_channel_group_links_group_id'), 'channel_group_links', ['group_id'])

    op.create_table(
        'discovery_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('youtube_channel_id', sa.String(length=64), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('method', sa.String(length=16), nullable=False),
        sa.Column('query_id', sa.Integer(), nullable=True),
        sa.Column('query_text', sa.String(length=256), nullable=True),
        sa.Column('source_detail', sa.Text(), nullable=True),
        sa.Column('youtube_video_id', sa.String(length=32), nullable=True),
        sa.Column('region_code', sa.String(length=8), nullable=True),
        sa.Column('relevance_language', sa.String(length=16), nullable=True),
        sa.Column('group_id', sa.Integer(), nullable=True),
        sa.Column('candidate_niche', sa.String(length=128), nullable=True),
        sa.Column('was_new', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['query_id'], ['discovery_queries.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['group_id'], ['research_groups.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    for col in ('channel_id', 'youtube_channel_id', 'observed_at', 'query_id', 'group_id'):
        op.create_index(op.f(f'ix_discovery_events_{col}'), 'discovery_events', [col])
    op.create_index('ix_discevent_channel_time', 'discovery_events', ['channel_id', 'observed_at'])

    op.create_table(
        'channel_review_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('field', sa.String(length=32), nullable=False),
        sa.Column('old_value', sa.String(length=256), nullable=True),
        sa.Column('new_value', sa.String(length=256), nullable=True),
        sa.Column('group_id', sa.Integer(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('changed_by', sa.String(length=16), nullable=False),
        sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['group_id'], ['research_groups.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_channel_review_events_channel_id'), 'channel_review_events', ['channel_id'])
    op.create_index(op.f('ix_channel_review_events_group_id'), 'channel_review_events', ['group_id'])
    op.create_index('ix_reviewevent_channel_time', 'channel_review_events', ['channel_id', 'changed_at'])

    op.create_table(
        'channel_labels',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('channel_id', sa.Integer(), nullable=False),
        sa.Column('label', sa.String(length=32), nullable=False),
        sa.Column('set_by', sa.String(length=16), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('set_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['channel_id'], ['channels.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('channel_id', 'label', name='uq_channel_label'),
    )
    op.create_index(op.f('ix_channel_labels_channel_id'), 'channel_labels', ['channel_id'])

    for table in GROUP_FK_TABLES:
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column('group_id', sa.Integer(), nullable=True))
            b.create_foreign_key(f'fk_{table}_group_id', 'research_groups', ['group_id'], ['id'], ondelete='SET NULL')
            b.create_index(f'ix_{table}_group_id', ['group_id'])
    with op.batch_alter_table('channels') as b:
        b.add_column(sa.Column('candidate_niche', sa.String(length=128), nullable=True))
        b.add_column(sa.Column('candidate_subniche', sa.String(length=128), nullable=True))

    _backfill()


def _backfill() -> None:
    conn = op.get_bind()
    for slug, name, desc in GROUPS:
        if conn.execute(sa.text("SELECT 1 FROM research_groups WHERE slug=:s"), {"s": slug}).first() is None:
            conn.execute(sa.text("INSERT INTO research_groups (slug, name, description, created_by, created_at) "
                                 "VALUES (:s, :n, :d, 'migration', CURRENT_TIMESTAMP)"), {"s": slug, "n": name, "d": desc})
    gid = {r.slug: r.id for r in conn.execute(sa.text("SELECT id, slug FROM research_groups"))}

    # 1) niches, then queries and topics through their niche
    for n in conn.execute(sa.text("SELECT id, name FROM niches")).fetchall():
        g = NICHE_TO_GROUP.get((n.name or "").strip().lower())
        if g:
            conn.execute(sa.text("UPDATE niches SET group_id=:g WHERE id=:i AND group_id IS NULL"), {"g": gid[g], "i": n.id})
    for table in ("discovery_queries", "research_topics"):
        conn.execute(sa.text(f"UPDATE {table} SET group_id=(SELECT group_id FROM niches WHERE niches.id={table}.niche_id) "
                             f"WHERE group_id IS NULL AND niche_id IS NOT NULL"))

    def link(channel_id, group_slug, role, reason):
        exists = conn.execute(sa.text("SELECT 1 FROM channel_group_links WHERE channel_id=:c AND group_id=:g"),
                              {"c": channel_id, "g": gid[group_slug]}).first()
        if exists:
            return
        conn.execute(sa.text("INSERT INTO channel_group_links (channel_id, group_id, role, reason, approved_by, created_at) "
                             "VALUES (:c, :g, :r, :why, 'migration', CURRENT_TIMESTAMP)"),
                     {"c": channel_id, "g": gid[group_slug], "r": role, "why": reason})
        conn.execute(sa.text("INSERT INTO channel_review_events (channel_id, field, old_value, new_value, group_id, reason, "
                             "changed_by, changed_at) VALUES (:c, 'group', NULL, :v, :g, :why, 'migration', CURRENT_TIMESTAMP)"),
                     {"c": channel_id, "v": f"{group_slug}:{role}", "g": gid[group_slug], "why": reason})

    # 2) owned channels: only rows that really are marked owned
    for c in conn.execute(sa.text("SELECT id, youtube_channel_id, niche_label FROM channels WHERE is_owned=1")).fetchall():
        g = OWNED_IDS.get(c.youtube_channel_id) or NICHE_TO_GROUP.get((c.niche_label or "").strip().lower())
        if g:
            link(c.id, g, "owned", "Owned channel (from the owner's channel list and niche)")
    owned_group = {r.channel_id: r.group_id for r in conn.execute(sa.text(
        "SELECT channel_id, group_id FROM channel_group_links WHERE role='owned'"))}
    slug_of = {v: k for k, v in gid.items()}

    # 3) relationships the owner made: B is <type> of owned A -> B joins A's group
    for r in conn.execute(sa.text(
            "SELECT r.id, r.owned_channel_id, r.other_channel_id, r.relationship_type, o.is_owned AS other_owned, "
            "o.youtube_channel_id AS other_yt FROM channel_relationships r "
            "JOIN channels o ON o.id = r.other_channel_id")).fetchall():
        g = owned_group.get(r.owned_channel_id)
        # An owner's channel is never a competitor or reference, even in a database where
        # fix-ownership hasn't run yet and the row still says otherwise (FuturesTech).
        if g is None or r.other_owned or r.other_yt in OWNED_IDS:
            continue
        link(r.other_channel_id, slug_of[g], REL_ROLE.get(r.relationship_type, "research"),
             f"From your relationship #{r.id} ({r.relationship_type})")

    # 4) channels the owner classified, whose niche label (set by the owner or the owner's search) maps to a group
    for c in conn.execute(sa.text(
            "SELECT id, youtube_channel_id, classification, niche_label FROM channels WHERE is_owned=0")).fetchall():
        if c.youtube_channel_id in OWNED_IDS:
            continue
        role = CLASS_ROLE.get(c.classification)
        g = NICHE_TO_GROUP.get((c.niche_label or "").strip().lower())
        if role and g:
            link(c.id, g, role, f"You classified it as {c.classification} with niche label '{c.niche_label}'")

    # 5) discovery history starts from the first discovery already recorded
    conn.execute(sa.text(
        "INSERT INTO discovery_events (channel_id, youtube_channel_id, observed_at, method, source_detail, "
        "candidate_niche, was_new) SELECT id, youtube_channel_id, discovered_at, 'legacy', discovery_source, "
        "niche_label, 1 FROM channels WHERE discovered_at IS NOT NULL"))


def downgrade() -> None:
    with op.batch_alter_table('channels') as b:
        b.drop_column('candidate_subniche')
        b.drop_column('candidate_niche')
    for table in reversed(GROUP_FK_TABLES):
        with op.batch_alter_table(table) as b:
            b.drop_index(f'ix_{table}_group_id')
            b.drop_constraint(f'fk_{table}_group_id', type_='foreignkey')
            b.drop_column('group_id')
    op.drop_index(op.f('ix_channel_labels_channel_id'), table_name='channel_labels')
    op.drop_table('channel_labels')
    op.drop_index('ix_reviewevent_channel_time', table_name='channel_review_events')
    op.drop_index(op.f('ix_channel_review_events_group_id'), table_name='channel_review_events')
    op.drop_index(op.f('ix_channel_review_events_channel_id'), table_name='channel_review_events')
    op.drop_table('channel_review_events')
    op.drop_index('ix_discevent_channel_time', table_name='discovery_events')
    for col in ('group_id', 'query_id', 'observed_at', 'youtube_channel_id', 'channel_id'):
        op.drop_index(op.f(f'ix_discovery_events_{col}'), table_name='discovery_events')
    op.drop_table('discovery_events')
    op.drop_index(op.f('ix_channel_group_links_group_id'), table_name='channel_group_links')
    op.drop_index(op.f('ix_channel_group_links_channel_id'), table_name='channel_group_links')
    op.drop_table('channel_group_links')
    op.drop_index(op.f('ix_research_groups_slug'), table_name='research_groups')
    op.drop_table('research_groups')
