"""Versioned document revisions, matches and deterministic audit history."""
import sqlalchemy as sa
from alembic import op

revision = "c12000000012"
down_revision = "b10000000010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("extractionrevision",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.UniqueConstraint("document_id", "version"))
    op.create_table("itemmatch",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("document.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("snapshot", sa.JSON(), nullable=False))
    op.create_table("auditrun",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("profile", sa.String(), nullable=False), sa.Column("rule_version", sa.String(), nullable=False),
        sa.Column("input_versions", sa.JSON(), nullable=False), sa.Column("signature", sa.JSON(), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=False))


def downgrade():
    for table in ("auditrun", "itemmatch", "extractionrevision"):
        op.drop_table(table)
