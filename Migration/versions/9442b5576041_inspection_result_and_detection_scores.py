"""inspection result and detection scores

Where the final inspection document of an inspection is, and the scores of the tower and
circuit boxes of a frame, which the document reports.

Revision ID: 9442b5576041
Revises: 4b2a5697e9ce
Create Date: 2026-11-12 17:16:07.018045
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '9442b5576041'
down_revision: Union[str, None] = '4b2a5697e9ce'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('frame_detections', sa.Column('tower_confidences', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True))
    op.add_column('frame_detections', sa.Column('circuit_confidences', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True))
    op.add_column('inspections', sa.Column('result_path', sa.String(length=1024), nullable=True))


def downgrade() -> None:
    op.drop_column('inspections', 'result_path')
    op.drop_column('frame_detections', 'circuit_confidences')
    op.drop_column('frame_detections', 'tower_confidences')
