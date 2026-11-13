"""component detection terms

Sol is one model of the OpenAI family, and YOLO is one family of ML detectors. The
columns named after Sol are renamed after OpenAI, with the model that ran recorded in
`openai_model`, and the detector's column is renamed after its stage.

Revision ID: 7a1c0e5b9d32
Revises: 415938d2d6dd
Create Date: 2026-11-11 19:30:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = '7a1c0e5b9d32'
down_revision: Union[str, None] = '415938d2d6dd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RENAMES = (
    ('yolo_detections', 'ml_detections'),
    ('sol_detections', 'openai_detections'),
    ('sol_message', 'openai_message'),
    ('sol_model', 'openai_model'),
    ('sol_input_tokens', 'openai_input_tokens'),
    ('sol_output_tokens', 'openai_output_tokens'),
)


def upgrade() -> None:
    for old, new in RENAMES:
        op.alter_column('component_detections', old, new_column_name=new)


def downgrade() -> None:
    for old, new in RENAMES:
        op.alter_column('component_detections', new, new_column_name=old)
