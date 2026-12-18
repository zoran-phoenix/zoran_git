"""Remove template demo items.

Revision ID: ca0f36d8b901
Revises: fe56fa70289e
"""
from alembic import op

revision = "ca0f36d8b901"
down_revision = "fe56fa70289e"
branch_labels = None
depends_on = None

def upgrade():
    op.drop_table("item")

def downgrade():
    raise RuntimeError("Restore the pre-migration backup to recover demo items")
