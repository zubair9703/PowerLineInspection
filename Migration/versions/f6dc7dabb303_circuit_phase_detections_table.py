"""circuit phase detections table

The circuits and phase points the OpenAI vision model gives for an image of the tower,
one row per image, beside the circuits the phase model proposed, with the tokens consumed
and the workflow that ran.

Revision ID: f6dc7dabb303
Revises: 8652624793d7
Create Date: 2026-11-17 11:49:53.859517
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = 'f6dc7dabb303'
down_revision: Union[str, None] = '8652624793d7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('circuit_phase_detections',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('media_id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.String(length=255), nullable=True),
    sa.Column('image_id', sa.String(length=255), nullable=False),
    sa.Column('inference_mode', sa.String(length=10), nullable=False),
    sa.Column('ml_detections', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('openai_detections', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('circuit_count', sa.Integer(), nullable=False),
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
    op.create_index(op.f('ix_circuit_phase_detections_inspection_id'), 'circuit_phase_detections', ['inspection_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_circuit_phase_detections_inspection_id'), table_name='circuit_phase_detections')
    op.drop_table('circuit_phase_detections')
