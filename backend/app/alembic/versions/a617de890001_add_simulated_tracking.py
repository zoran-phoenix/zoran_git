"""Persistent UTC demo clocks, immutable package events and alert history."""
from alembic import op
import sqlalchemy as sa

revision = "a617de890001"
down_revision = "f591b2d390ad"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("trackingclock",
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("demo_now", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tracking_version", sa.Integer(), nullable=False))
    op.execute("INSERT INTO trackingclock (shipment_id, demo_now, tracking_version) SELECT id, CURRENT_TIMESTAMP, 1 FROM shipment")
    op.create_table("trackingevent",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("package_id", sa.Uuid(), sa.ForeignKey("package.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("event_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False))
    op.create_index("ix_trackingevent_shipment_id", "trackingevent", ["shipment_id"])
    op.create_index("ix_trackingevent_package_id", "trackingevent", ["package_id"])
    op.create_table("trackingadvance",
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("hours", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("trackingalert",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("package_id", sa.Uuid(), sa.ForeignKey("package.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("rule", sa.String(), nullable=False),
        sa.Column("rule_version", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("source_event_id", sa.Uuid(), sa.ForeignKey("trackingevent.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("quote_id", sa.Uuid(), sa.ForeignKey("quotesnapshot.id")),
        sa.Column("channel_id", sa.String()),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("recovery_event_id", sa.Uuid(), sa.ForeignKey("trackingevent.id", ondelete="RESTRICT")))
    op.create_index("ix_trackingalert_shipment_id", "trackingalert", ["shipment_id"])
    op.create_index("uq_trackingalert_active", "trackingalert", ["package_id", "rule"], unique=True, postgresql_where=sa.text("closed_at IS NULL"))


def downgrade():
    for table in ("trackingalert", "trackingadvance", "trackingevent", "trackingclock"):
        op.drop_table(table)
