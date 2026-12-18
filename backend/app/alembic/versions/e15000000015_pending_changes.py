"""Persist confirmed changes and their atomic replay snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "e15000000015"
down_revision = "d13000000013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("pendingchange",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(), nullable=False),
        sa.Column("expected_version", sa.Integer(), nullable=False),
        sa.Column("source_revision_id", sa.Uuid(), nullable=True),
        *(sa.Column(name, sa.JSON(), nullable=False) for name in ("patch", "old_value", "new_value", "invalidation")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True))
    op.create_index("ix_pendingchange_owner_id", "pendingchange", ["owner_id"])


def downgrade():
    op.drop_table("pendingchange")
