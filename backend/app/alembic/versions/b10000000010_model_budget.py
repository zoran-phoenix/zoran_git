"""Atomic model budget and immutable per-call pricing snapshot."""

import sqlalchemy as sa
from alembic import op

revision = "b10000000010"
down_revision = "b72000000001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "budgetmonth",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("spent_estimate", sa.Numeric(38, 18), nullable=False),
        sa.Column("reserved", sa.Numeric(38, 18), nullable=False),
        sa.Column("pause_reason", sa.String()),
        sa.CheckConstraint("spent_estimate >= 0 AND reserved >= 0"),
    )
    op.create_table(
        "usagereservation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("user.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column(
            "month", sa.String(7), sa.ForeignKey("budgetmonth.month"), nullable=False
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("estimated_input_tokens", sa.Integer(), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("endpoint", sa.String(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("input_price", sa.Numeric(24, 12), nullable=False),
        sa.Column("output_price", sa.Numeric(24, 12), nullable=False),
        sa.Column("reserved", sa.Numeric(38, 18), nullable=False),
        sa.Column("spent_estimate", sa.Numeric(38, 18), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("reconciliation_evidence", sa.String()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("owner_id", "request_id"),
        sa.CheckConstraint("estimated_input_tokens > 0 AND max_output_tokens > 0"),
        sa.CheckConstraint("reserved >= 0 AND spent_estimate >= 0"),
        sa.CheckConstraint("status IN ('reserved', 'uncertain', 'settled')"),
    )
    op.create_index("ix_usagereservation_owner_id", "usagereservation", ["owner_id"])
    op.create_index("ix_usagereservation_month", "usagereservation", ["month"])


def downgrade():
    op.drop_table("usagereservation")
    op.drop_table("budgetmonth")
