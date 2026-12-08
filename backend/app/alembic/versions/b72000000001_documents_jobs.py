"""Protected originals and recoverable processing jobs."""
from alembic import op
import sqlalchemy as sa

revision = 'b72000000001'
down_revision = 'a617de890002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('job',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('owner_id', sa.Uuid(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False),
        sa.Column('shipment_id', sa.Uuid(), sa.ForeignKey('shipment.id', ondelete='CASCADE'), nullable=False),
        sa.Column('schema_version', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('stage', sa.String(), nullable=False),
        sa.Column('input_versions', sa.JSON(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('stage_results', sa.JSON(), nullable=False),
        sa.Column('worker_id', sa.String()),
        sa.Column('attempt', sa.Integer(), nullable=False),
        sa.Column('error_category', sa.String()),
        sa.Column('heartbeat', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('pending','running','succeeded','failed','interrupted')"),
        sa.CheckConstraint("stage IN ('ocr','structure','audit')"))
    for column in ('owner_id', 'shipment_id', 'status'):
        op.create_index(f'ix_job_{column}', 'job', [column])
    op.create_table('document',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('shipment_id', sa.Uuid(), sa.ForeignKey('shipment.id', ondelete='CASCADE'), nullable=False),
        sa.Column('job_id', sa.Uuid(), sa.ForeignKey('job.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('profile', sa.String(), nullable=False),
        sa.Column('document_type', sa.String(), nullable=False),
        sa.Column('storage_key', sa.String(), nullable=False, unique=True),
        sa.Column('original_name', sa.String(), nullable=False),
        sa.Column('media_type', sa.String(), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_document_shipment_id', 'document', ['shipment_id'])


def downgrade():
    op.drop_table('document')
    op.drop_table('job')
