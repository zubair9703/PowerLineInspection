"""output path

The annotated output is a video for a video run and an image overlay for an image run,
so the column that points at it is no longer video-only.

Revision ID: c3f7a1e86b24
Revises: 9b2e41c7d5a0
Create Date: 2026-11-11 17:00:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = 'c3f7a1e86b24'
down_revision: Union[str, None] = '9b2e41c7d5a0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('inspections', 'output_video_path', new_column_name='output_path')


def downgrade() -> None:
    op.alter_column('inspections', 'output_path', new_column_name='output_video_path')
