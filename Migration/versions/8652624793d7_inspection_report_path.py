"""inspection report path

Where the inspection report for the client, a PDF made from the inspection document, was
written. Null for an inspection that has no report.

Revision ID: 8652624793d7
Revises: f4c71b279078
Create Date: 2026-11-16 16:59:53.194043
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '8652624793d7'
down_revision: Union[str, None] = 'f4c71b279078'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('inspections', sa.Column('report_path', sa.String(length=1024), nullable=True))


def downgrade() -> None:
    op.drop_column('inspections', 'report_path')
