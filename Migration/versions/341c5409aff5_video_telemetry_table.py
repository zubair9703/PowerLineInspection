"""video telemetry table

The telemetry of a video's frames moves out of the frame detection rows into a table of
its own, one row per frame, with its main values as columns. What the frame rows hold is
copied across before their telemetry columns are dropped: the full record where there is
one, and the position and speed of runs stored before records were kept. An image's
frame record goes to image_telemetry, unless the image already has a row there.

Revision ID: 341c5409aff5
Revises: 45d9e9a994a6
Create Date: 2026-11-12 09:29:00.322029
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '341c5409aff5'
down_revision: Union[str, None] = '45d9e9a994a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('video_telemetry',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.Integer(), nullable=False),
    sa.Column('frame_index', sa.Integer(), nullable=False),
    sa.Column('timestamp_s', sa.Float(), nullable=True),
    sa.Column('validation_status', sa.String(length=10), nullable=True),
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
    sa.Column('ground_speed', sa.Float(), nullable=True),
    sa.Column('vertical_speed', sa.Float(), nullable=True),
    sa.Column('focal_length', sa.Float(), nullable=True),
    sa.Column('record', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.ForeignKeyConstraint(['inspection_id'], ['inspections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('inspection_id', 'frame_index', name='uq_video_telemetry_inspection_frame')
    )
    op.create_index(op.f('ix_video_telemetry_inspection_id'), 'video_telemetry', ['inspection_id'], unique=False)
    # Video frames that hold a telemetry record.
    op.execute("""
        INSERT INTO video_telemetry
            (inspection_id, frame_index, timestamp_s, validation_status, latitude, longitude,
             altitude, relative_altitude, flight_heading, flight_pitch, flight_roll,
             gimbal_yaw, gimbal_pitch, gimbal_roll, ground_speed, vertical_speed,
             focal_length, record)
        SELECT f.inspection_id, f.frame_index,
               (f.telemetry->>'timestamp')::float,
               f.telemetry->>'validation_status',
               (f.telemetry->'gps'->>'latitude')::float,
               (f.telemetry->'gps'->>'longitude')::float,
               (f.telemetry->'gps'->>'altitude')::float,
               (f.telemetry->'flight'->>'relative_altitude')::float,
               (f.telemetry->'flight'->>'heading')::float,
               (f.telemetry->'flight'->>'pitch')::float,
               (f.telemetry->'flight'->>'roll')::float,
               (f.telemetry->'gimbal'->>'yaw')::float,
               (f.telemetry->'gimbal'->>'pitch')::float,
               (f.telemetry->'gimbal'->>'roll')::float,
               (f.telemetry->'flight'->>'ground_speed')::float,
               (f.telemetry->'flight'->>'vertical_speed')::float,
               (f.telemetry->'camera'->>'focal_length')::float,
               f.telemetry
        FROM frame_detections f JOIN inspections i ON i.id = f.inspection_id
        WHERE i.media_type = 'video' AND jsonb_typeof(f.telemetry) = 'object'
    """)
    # Video frames from before records were kept: a position and a speed only.
    op.execute("""
        INSERT INTO video_telemetry
            (inspection_id, frame_index, latitude, longitude, altitude, gimbal_yaw,
             ground_speed)
        SELECT f.inspection_id, f.frame_index, f.camera_lat, f.camera_lon, f.camera_alt,
               f.heading_deg, f.speed_ms
        FROM frame_detections f JOIN inspections i ON i.id = f.inspection_id
        WHERE i.media_type = 'video' AND f.camera_lat IS NOT NULL
          AND jsonb_typeof(f.telemetry) IS DISTINCT FROM 'object'
    """)
    # An image's frame record, where the image has no telemetry row yet.
    op.execute("""
        INSERT INTO image_telemetry
            (inspection_id, captured_at, validation_status, latitude, longitude, altitude,
             relative_altitude, flight_heading, flight_pitch, flight_roll, gimbal_yaw,
             gimbal_pitch, gimbal_roll, rangefinder_distance, rangefinder_valid,
             target_latitude, target_longitude, target_altitude, focal_length, record,
             created_at)
        SELECT f.inspection_id,
               (f.telemetry->>'captured_at')::timestamptz,
               f.telemetry->>'validation_status',
               (f.telemetry->'gps'->>'latitude')::float,
               (f.telemetry->'gps'->>'longitude')::float,
               (f.telemetry->'gps'->>'altitude')::float,
               (f.telemetry->'flight'->>'relative_altitude')::float,
               (f.telemetry->'flight'->>'heading')::float,
               (f.telemetry->'flight'->>'pitch')::float,
               (f.telemetry->'flight'->>'roll')::float,
               (f.telemetry->'gimbal'->>'yaw')::float,
               (f.telemetry->'gimbal'->>'pitch')::float,
               (f.telemetry->'gimbal'->>'roll')::float,
               (f.telemetry->'rangefinder'->>'distance')::float,
               (f.telemetry->'rangefinder'->>'valid')::boolean,
               (f.telemetry->'rangefinder'->>'target_latitude')::float,
               (f.telemetry->'rangefinder'->>'target_longitude')::float,
               (f.telemetry->'rangefinder'->>'target_altitude')::float,
               (f.telemetry->'camera'->>'focal_length')::float,
               f.telemetry,
               now()
        FROM frame_detections f JOIN inspections i ON i.id = f.inspection_id
        WHERE i.media_type = 'image' AND jsonb_typeof(f.telemetry) = 'object'
          AND NOT EXISTS (SELECT 1 FROM image_telemetry t
                          WHERE t.inspection_id = f.inspection_id)
    """)
    for column in ('telemetry', 'camera_lat', 'camera_lon', 'camera_alt', 'heading_deg',
                   'speed_ms'):
        op.drop_column('frame_detections', column)


def downgrade() -> None:
    op.add_column('frame_detections',
                  sa.Column('telemetry', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    for column in ('camera_lat', 'camera_lon', 'camera_alt', 'heading_deg', 'speed_ms'):
        op.add_column('frame_detections', sa.Column(column, sa.Float(), nullable=True))
    op.execute("""
        UPDATE frame_detections AS f
        SET telemetry = v.record, camera_lat = v.latitude, camera_lon = v.longitude,
            camera_alt = v.altitude, heading_deg = v.gimbal_yaw, speed_ms = v.ground_speed
        FROM video_telemetry AS v
        WHERE v.inspection_id = f.inspection_id AND v.frame_index = f.frame_index
    """)
    # An image's telemetry stays in image_telemetry and is copied back to its frame too.
    op.execute("""
        UPDATE frame_detections AS f
        SET telemetry = t.record, camera_lat = t.latitude, camera_lon = t.longitude,
            camera_alt = t.altitude, heading_deg = t.gimbal_yaw
        FROM image_telemetry AS t
        WHERE t.inspection_id = f.inspection_id AND f.frame_index = 0
    """)
    op.drop_index(op.f('ix_video_telemetry_inspection_id'), table_name='video_telemetry')
    op.drop_table('video_telemetry')
