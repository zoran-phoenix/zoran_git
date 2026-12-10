"""Persist fixed shipment workbook preflights and atomic replay results."""
from alembic import op
import sqlalchemy as sa

revision = "d13000000013"
down_revision = "c12000000012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("importpreflight",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("storage_path", sa.String(), nullable=False),
        sa.Column("file_hash", sa.String(), nullable=False),
        sa.Column("snapshot_hash", sa.String(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("shipment_ids", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_importpreflight_owner_id", "importpreflight", ["owner_id"])


def downgrade():
    op.drop_table("importpreflight")
