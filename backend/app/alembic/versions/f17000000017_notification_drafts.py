"""Confirmed notification jobs and append-only draft revisions."""
from alembic import op
import sqlalchemy as sa

revision = "f17000000017"
down_revision = "f16000000016"
branch_labels = None
depends_on = None


def upgrade():
    # The pre-existing stage check was unnamed; resolve only its exact definition.
    op.execute("""DO $$ DECLARE c record; BEGIN
      FOR c IN SELECT conname FROM pg_constraint WHERE conrelid='job'::regclass AND contype='c'
        AND pg_get_constraintdef(oid) LIKE '%stage%'
      LOOP EXECUTE format('ALTER TABLE job DROP CONSTRAINT %I', c.conname); END LOOP;
    END $$""")
    op.create_check_constraint("job_stage", "job", "stage IN ('ocr','structure','audit','draft')")
    op.create_table("notificationconfirmation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alert_id", sa.Uuid(), sa.ForeignKey("trackingalert.id", ondelete="CASCADE"), nullable=False),
        *(sa.Column(k, sa.Integer(), nullable=False) for k in ("alert_version", "tracking_version", "credential_version")),
        sa.Column("language", sa.String(), nullable=False), sa.Column("latest_job_id", sa.Uuid()),
        sa.UniqueConstraint("owner_id", "alert_id", "alert_version", "tracking_version", "language"))
    op.create_table("draftrequest",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("request_id", sa.Uuid(), primary_key=True),
        sa.Column("confirmation_id", sa.Uuid(), sa.ForeignKey("notificationconfirmation.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("job.id", ondelete="CASCADE"), nullable=False),
        sa.Column("regenerate", sa.Boolean(), nullable=False))
    op.create_table("notificationdraft",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("confirmation_id", sa.Uuid(), sa.ForeignKey("notificationconfirmation.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("job.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("text", sa.String(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False), sa.Column("evidence", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("job_id", "version"))


def downgrade():
    op.drop_table("notificationdraft")
    op.drop_table("draftrequest")
    op.drop_table("notificationconfirmation")
    op.execute("DELETE FROM job WHERE stage='draft'")
    op.drop_constraint("job_stage", "job", type_="check")
    op.create_check_constraint("job_stage", "job", "stage IN ('ocr','structure','audit')")
