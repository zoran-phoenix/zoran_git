"""Retain alerts invalidated by late facts without claiming recovery."""

import sqlalchemy as sa
from alembic import op

revision = "a617de890002"
down_revision = "a617de890001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "trackingalert", sa.Column("corrected_at", sa.DateTime(timezone=True))
    )
    op.drop_index("uq_trackingalert_active", table_name="trackingalert")
    op.create_index(
        "uq_trackingalert_active",
        "trackingalert",
        ["package_id", "rule"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL AND corrected_at IS NULL"),
    )


def downgrade():
    # Never silently reactivate corrected rows during a downgrade.
    connection = op.get_bind()
    if connection.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM trackingalert WHERE corrected_at IS NOT NULL)"
        )
    ).scalar():
        raise RuntimeError(
            "Cannot remove correction history while corrected alerts exist"
        )
    op.drop_index("uq_trackingalert_active", table_name="trackingalert")
    op.drop_column("trackingalert", "corrected_at")
    op.create_index(
        "uq_trackingalert_active",
        "trackingalert",
        ["package_id", "rule"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
