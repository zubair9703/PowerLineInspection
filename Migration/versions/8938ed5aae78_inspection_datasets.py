"""inspection datasets

Adds the table of inspection datasets and ties each media run to its dataset. Runs made
before datasets keep a null dataset_id.

Revision ID: 8938ed5aae78
Revises: d2963278f58c
Create Date: 2026-11-12 11:51:25.753312
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8938ed5aae78'
down_revision: Union[str, None] = 'd2963278f58c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('inspection_datasets',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('normalized_id', sa.String(length=255), nullable=False),
    sa.Column('source_path', sa.String(length=1024), nullable=False),
    sa.Column('local_path', sa.String(length=1024), nullable=True),
    sa.Column('workflow_id', sa.String(length=255), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_inspection_datasets_normalized_id'), 'inspection_datasets', ['normalized_id'], unique=True)
    op.create_index(op.f('ix_inspection_datasets_status'), 'inspection_datasets', ['status'], unique=False)
    op.add_column('inspections', sa.Column('dataset_id', sa.Integer(), nullable=True))
    op.add_column('inspections', sa.Column('category', sa.String(length=20), nullable=True))
    op.add_column('inspections', sa.Column('spectrum', sa.String(length=10), nullable=True))
    op.create_index(op.f('ix_inspections_dataset_id'), 'inspections', ['dataset_id'], unique=False)
    op.create_foreign_key('inspections_dataset_id_fkey', 'inspections', 'inspection_datasets', ['dataset_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint('inspections_dataset_id_fkey', 'inspections', type_='foreignkey')
    op.drop_index(op.f('ix_inspections_dataset_id'), table_name='inspections')
    op.drop_column('inspections', 'spectrum')
    op.drop_column('inspections', 'category')
    op.drop_column('inspections', 'dataset_id')
    op.drop_index(op.f('ix_inspection_datasets_status'), table_name='inspection_datasets')
    op.drop_index(op.f('ix_inspection_datasets_normalized_id'), table_name='inspection_datasets')
    op.drop_table('inspection_datasets')
