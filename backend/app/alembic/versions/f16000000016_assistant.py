"""Durable bounded assistant sessions, turns and tool evidence."""
from alembic import op
import sqlalchemy as sa

revision = "f16000000016"
down_revision = "e15000000015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("conversation",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipment.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("active_turn_id", sa.Uuid()),
        sa.UniqueConstraint("owner_id", "request_id"))
    op.create_index("ix_conversation_owner_id", "conversation", ["owner_id"])
    op.create_table("assistantturn",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversation.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("credential_version", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error_category", sa.String()),
        sa.Column("tool_rounds", sa.Integer(), nullable=False),
        sa.Column("answer", sa.String()),
        *(sa.Column(name, sa.JSON(), nullable=False) for name in ("messages", "citations", "source_versions")),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", "request_id"))
    op.create_index("ix_assistantturn_conversation_id", "assistantturn", ["conversation_id"])
    op.create_table("assistanttool",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("turn_id", sa.Uuid(), sa.ForeignKey("assistantturn.id", ondelete="CASCADE"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("source_versions", sa.JSON(), nullable=False),
        sa.UniqueConstraint("turn_id", "round", "call_id"))
    op.create_index("ix_assistanttool_turn_id", "assistanttool", ["turn_id"])


def downgrade():
    op.drop_table("assistanttool")
    op.drop_table("assistantturn")
    op.drop_table("conversation")
