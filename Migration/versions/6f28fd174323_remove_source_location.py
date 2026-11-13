"""remove source location

Drops the source location path, and the distances and bearings measured to it.

Revision ID: 6f28fd174323
Revises: 1f023288a870
Create Date: 2026-11-11 12:22:59.199102
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '6f28fd174323'
down_revision: Union[str, None] = '1f023288a870'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column('frame_detections', 'source_distance_m')
    op.drop_column('frame_detections', 'source_bearing_deg')
    op.drop_column('frame_detections', 'source_relative_deg')
    op.drop_column('inspections', 'source_geojson_path')
    op.drop_column('inspections', 'source_distance_end_m')
    op.drop_column('inspections', 'source_distance_start_m')


def downgrade() -> None:
    op.add_column('inspections', sa.Column('source_distance_start_m', sa.Float(), nullable=True))
    op.add_column('inspections', sa.Column('source_distance_end_m', sa.Float(), nullable=True))
    # The column was NOT NULL. Existing rows are given an empty path so it can be again;
    # the dropped values themselves cannot be brought back.
    op.add_column('inspections', sa.Column('source_geojson_path', sa.String(length=1024),
                                           nullable=False, server_default=''))
    op.alter_column('inspections', 'source_geojson_path', server_default=None)
    op.add_column('frame_detections', sa.Column('source_relative_deg', sa.Float(), nullable=True))
    op.add_column('frame_detections', sa.Column('source_bearing_deg', sa.Float(), nullable=True))
    op.add_column('frame_detections', sa.Column('source_distance_m', sa.Float(), nullable=True))
