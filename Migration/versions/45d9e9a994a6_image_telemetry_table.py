"""image telemetry table

The telemetry of a still or zoomed image moves out of the component detection row into a
table of its own, one row per image, with its main values as columns. Records already
stored on component rows are copied across before that field is dropped.

Revision ID: 45d9e9a994a6
Revises: 98f926c0ad6c
Create Date: 2026-11-12 09:24:37.177333
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '45d9e9a994a6'
down_revision: Union[str, None] = '98f926c0ad6c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('image_telemetry',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.Integer(), nullable=False),
    sa.Column('captured_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('validation_status', sa.String(length=10), nullable=False),
    sa.Column('latitude', sa.Float(), nullable=True),
    sa.Column('longitude', sa.Float(), nullable=True),
    sa.Column('altitude', sa.Float(), nullable=True),
    sa.Column('relative_altitude', sa.Float(), nullable=True),
    sa.Column('flight_heading', sa.Float(), nullable=True),
    sa.Column('flight_pitch', sa.Float(), nullable=True),
    sa.Column('flight_roll', sa.Float(), nullable=True),
    sa.Column('gimbal_yaw', sa.Float(), nullable=True),
    sa.Column('gimbal_pitch', sa.Float(), nullable=True),
    sa.Column('gimbal_roll', sa.Float(), nullable=True),
    sa.Column('rangefinder_distance', sa.Float(), nullable=True),
    sa.Column('rangefinder_valid', sa.Boolean(), nullable=True),
    sa.Column('target_latitude', sa.Float(), nullable=True),
    sa.Column('target_longitude', sa.Float(), nullable=True),
    sa.Column('target_altitude', sa.Float(), nullable=True),
    sa.Column('focal_length', sa.Float(), nullable=True),
    sa.Column('record', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['inspection_id'], ['inspections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('inspection_id')
    )
    op.execute("""
        INSERT INTO image_telemetry
            (inspection_id, captured_at, validation_status, latitude, longitude, altitude,
             relative_altitude, flight_heading, flight_pitch, flight_roll, gimbal_yaw,
             gimbal_pitch, gimbal_roll, rangefinder_distance, rangefinder_valid,
             target_latitude, target_longitude, target_altitude, focal_length, record,
             created_at)
        SELECT inspection_id,
               (telemetry->>'captured_at')::timestamptz,
               telemetry->>'validation_status',
               (telemetry->'gps'->>'latitude')::float,
               (telemetry->'gps'->>'longitude')::float,
               (telemetry->'gps'->>'altitude')::float,
               (telemetry->'flight'->>'relative_altitude')::float,
               (telemetry->'flight'->>'heading')::float,
               (telemetry->'flight'->>'pitch')::float,
               (telemetry->'flight'->>'roll')::float,
               (telemetry->'gimbal'->>'yaw')::float,
               (telemetry->'gimbal'->>'pitch')::float,
               (telemetry->'gimbal'->>'roll')::float,
               (telemetry->'rangefinder'->>'distance')::float,
               (telemetry->'rangefinder'->>'valid')::boolean,
               (telemetry->'rangefinder'->>'target_latitude')::float,
               (telemetry->'rangefinder'->>'target_longitude')::float,
               (telemetry->'rangefinder'->>'target_altitude')::float,
               (telemetry->'camera'->>'focal_length')::float,
               telemetry,
               created_at
        FROM component_detections
        WHERE telemetry IS NOT NULL
    """)
    op.drop_column('component_detections', 'telemetry')


def downgrade() -> None:
    op.add_column('component_detections',
                  sa.Column('telemetry', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
                            nullable=True))
    op.execute("""
        UPDATE component_detections AS c SET telemetry = t.record
        FROM image_telemetry AS t WHERE t.inspection_id = c.inspection_id
    """)
    op.drop_table('image_telemetry')
