"""Retain whole-shipment simulated selection history."""
from alembic import op
import sqlalchemy as sa

revision = 'f591b2d390ad'
down_revision = 'f591b2d390ac'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('quoteselectionhistory',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('shipment_id', sa.Uuid(), sa.ForeignKey('shipment.id', ondelete='CASCADE'), nullable=False),
        sa.Column('quote_id', sa.Uuid(), sa.ForeignKey('quotesnapshot.id', ondelete='CASCADE'), nullable=False),
        sa.Column('channel_id', sa.String(), nullable=False),
        sa.Column('input_version', sa.Integer(), nullable=False),
        sa.Column('selected_at', sa.DateTime(), nullable=False),
    )
    op.create_index('ix_quoteselectionhistory_shipment_id', 'quoteselectionhistory', ['shipment_id'])
    op.create_index('ix_quoteselectionhistory_quote_id', 'quoteselectionhistory', ['quote_id'])


def downgrade():
    op.drop_table('quoteselectionhistory')
