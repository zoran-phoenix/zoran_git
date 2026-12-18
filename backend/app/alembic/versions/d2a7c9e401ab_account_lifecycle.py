"""Enforce initial password change and credential revocation.

Revision ID: d2a7c9e401ab
Revises: ca0f36d8b901
"""
import sqlalchemy as sa
from alembic import op

revision = "d2a7c9e401ab"
down_revision = "ca0f36d8b901"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("user", sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("user", sa.Column("credential_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("user", "credential_version")
    op.drop_column("user", "must_change_password")
