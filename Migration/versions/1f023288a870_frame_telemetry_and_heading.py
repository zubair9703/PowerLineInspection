"""frame telemetry and heading

Adds the per-frame telemetry record, and replaces the course columns with the camera
heading. The course was the direction of travel, which is a different quantity from the
direction the camera looks, so its values are dropped rather than carried over under the
new name.

Revision ID: 1f023288a870
Revises: 5acdcd2fadf9
Create Date: 2026-11-11 12:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '1f023288a870'
down_revision: Union[str, None] = '5acdcd2fadf9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('frame_detections',
                  sa.Column('telemetry', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('frame_detections', sa.Column('heading_deg', sa.Float(), nullable=True))
    op.drop_column('frame_detections', 'course_solved')
    op.drop_column('frame_detections', 'course_deg')


def downgrade() -> None:
    op.add_column('frame_detections', sa.Column('course_deg', sa.Float(), nullable=True))
    op.add_column('frame_detections', sa.Column('course_solved', sa.Boolean(), nullable=True))
    op.drop_column('frame_detections', 'heading_deg')
    op.drop_column('frame_detections', 'telemetry')
