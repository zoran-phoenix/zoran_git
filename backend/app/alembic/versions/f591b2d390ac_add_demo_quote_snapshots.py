"""Add deterministic quote snapshots and atomic whole-shipment selection."""
from alembic import op
import sqlalchemy as sa

revision = 'f591b2d390ac'
down_revision = 'e3b681aa901c'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('shipment', sa.Column('quote_version', sa.Integer(), nullable=False, server_default='1'))
    op.create_table('quotesnapshot',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('shipment_id', sa.Uuid(), sa.ForeignKey('shipment.id', ondelete='CASCADE'), nullable=False),
        sa.Column('shipment_version', sa.Integer(), nullable=False),
        sa.Column('input_version', sa.Integer(), nullable=False),
        sa.Column('input_signature', sa.String(), nullable=False),
        sa.Column('rule_version', sa.String(), nullable=False),
        sa.Column('currency', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('input_data', sa.JSON(), nullable=False),
        sa.Column('calculations', sa.JSON(), nullable=False),
        sa.Column('recommended_channel_id', sa.String(), nullable=True),
    )
    op.create_index('ix_quotesnapshot_shipment_id', 'quotesnapshot', ['shipment_id'])
    op.create_table('quoteselection',
        sa.Column('shipment_id', sa.Uuid(), sa.ForeignKey('shipment.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('quote_id', sa.Uuid(), sa.ForeignKey('quotesnapshot.id', ondelete='CASCADE'), nullable=False),
        sa.Column('channel_id', sa.String(), nullable=False),
        sa.Column('input_version', sa.Integer(), nullable=False),
        sa.Column('selected_at', sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table('quoteselection')
    op.drop_table('quotesnapshot')
    op.drop_column('shipment', 'quote_version')
