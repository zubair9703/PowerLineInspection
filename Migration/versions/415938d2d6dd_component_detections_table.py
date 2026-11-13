"""component detections table

Component detections move out of the frame rows into a table of their own, one row per
inspected image, where the image's telemetry is stored with them. Results already stored
on frame rows are copied across before the old column is dropped.

Revision ID: 415938d2d6dd
Revises: f4651176ec7f
Create Date: 2026-11-11 17:31:10.279494
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '415938d2d6dd'
down_revision: Union[str, None] = 'f4651176ec7f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('component_detections',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.Integer(), nullable=False),
    sa.Column('image_id', sa.String(length=255), nullable=False),
    sa.Column('telemetry', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('inference_mode', sa.String(length=10), nullable=False),
    sa.Column('yolo_detections', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('sol_detections', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('component_count', sa.Integer(), nullable=False),
    sa.Column('sol_message', sa.Text(), nullable=False),
    sa.Column('sol_model', sa.String(length=50), nullable=True),
    sa.Column('sol_input_tokens', sa.Integer(), nullable=True),
    sa.Column('sol_output_tokens', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['inspection_id'], ['inspections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('inspection_id')
    )
    # A frame row holds a JSON null where component detection did not run, so only
    # objects are copied. Those results were stored before image telemetry was read.
    op.execute("""
        INSERT INTO component_detections
            (inspection_id, image_id, inference_mode, yolo_detections, sol_detections,
             component_count, sol_message, sol_model, sol_input_tokens, sol_output_tokens,
             created_at)
        SELECT inspection_id,
               components->>'image_id',
               components->>'inference_mode',
               NULLIF(components->'yolo_output'->'detections', 'null'::jsonb),
               components->'sol_output'->'detections',
               jsonb_array_length(components->'sol_output'->'detections'),
               components->'sol_output'->>'message',
               components->'sol_usage'->>'model',
               (components->'sol_usage'->>'input_tokens')::integer,
               (components->'sol_usage'->>'output_tokens')::integer,
               now()
        FROM frame_detections
        WHERE jsonb_typeof(components) = 'object'
    """)
    op.drop_column('frame_detections', 'components')


def downgrade() -> None:
    op.add_column('frame_detections',
                  sa.Column('components', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    # The image's telemetry has no place in the old layout and is not carried back.
    op.execute("""
        UPDATE frame_detections AS f
        SET components = jsonb_build_object(
            'image_id', c.image_id,
            'inference_mode', c.inference_mode,
            'yolo_output', CASE WHEN c.yolo_detections IS NULL THEN NULL
                                ELSE jsonb_build_object('detections', c.yolo_detections) END,
            'sol_output', jsonb_build_object('message', c.sol_message,
                                             'detections', c.sol_detections),
            'sol_usage', jsonb_build_object('model', c.sol_model,
                                            'input_tokens', c.sol_input_tokens,
                                            'output_tokens', c.sol_output_tokens))
        FROM component_detections AS c
        WHERE c.inspection_id = f.inspection_id AND f.frame_index = 0
    """)
    op.drop_table('component_detections')
