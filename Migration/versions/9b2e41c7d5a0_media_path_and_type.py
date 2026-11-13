"""media path and type

A run inspects an image or a video, so the path column is no longer video-only and the
row records which of the two it is. Every existing run was a video.

Revision ID: 9b2e41c7d5a0
Revises: 4dc985d3d3dc
Create Date: 2026-11-11 16:30:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '9b2e41c7d5a0'
down_revision: Union[str, None] = '4dc985d3d3dc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('inspections', 'video_path', new_column_name='media_path')
    op.add_column('inspections', sa.Column('media_type', sa.String(length=10),
                                           nullable=False, server_default='video'))
    op.alter_column('inspections', 'media_type', server_default=None)


def downgrade() -> None:
    op.drop_column('inspections', 'media_type')
    op.alter_column('inspections', 'media_path', new_column_name='video_path')
