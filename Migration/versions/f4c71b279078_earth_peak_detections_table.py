"""earth peak detections table

The earth peaks the OpenAI vision model finds on an image of the tower, one row per image,
with the side each peak was given, the tokens consumed and the workflow that ran.

Revision ID: f4c71b279078
Revises: 9442b5576041
Create Date: 2026-11-13 10:46:10.183685
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'f4c71b279078'
down_revision: Union[str, None] = '9442b5576041'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('earth_peak_detections',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('media_id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.String(length=255), nullable=True),
    sa.Column('image_id', sa.String(length=255), nullable=False),
    sa.Column('earth_peaks', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('earth_peak_count', sa.Integer(), nullable=False),
    sa.Column('camera_yaw_deg', sa.Float(), nullable=True),
    sa.Column('openai_message', sa.Text(), nullable=False),
    sa.Column('openai_model', sa.String(length=50), nullable=True),
    sa.Column('openai_input_tokens', sa.Integer(), nullable=True),
    sa.Column('openai_cached_input_tokens', sa.Integer(), nullable=True),
    sa.Column('openai_output_tokens', sa.Integer(), nullable=True),
    sa.Column('workflow_id', sa.String(length=255), nullable=True),
    sa.Column('run_id', sa.String(length=255), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['inspection_id'], ['inspections.inspection_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['media_id'], ['inspection_media.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('media_id')
    )
    op.create_index(op.f('ix_earth_peak_detections_inspection_id'), 'earth_peak_detections', ['inspection_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_earth_peak_detections_inspection_id'), table_name='earth_peak_detections')
    op.drop_table('earth_peak_detections')
