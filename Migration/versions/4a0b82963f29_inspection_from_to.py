"""inspection from to

The stretch of line the tower stands on, from where to where, as it was given with the
request that started the inspection. Null when none was given.

Revision ID: 4a0b82963f29
Revises: f6dc7dabb303
Create Date: 2026-11-17 12:10:02.240248
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '4a0b82963f29'
down_revision: Union[str, None] = 'f6dc7dabb303'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('inspections', sa.Column('from_to', sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column('inspections', 'from_to')
