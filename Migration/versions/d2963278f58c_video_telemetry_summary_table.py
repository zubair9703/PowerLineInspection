"""video telemetry summary table

The summary of a video run's flight track moves off the inspection row into a table of its
own, one row per video run. Existing summaries are copied across before the columns are
dropped.

Revision ID: d2963278f58c
Revises: 341c5409aff5
Create Date: 2026-11-12 09:34:38.974027
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd2963278f58c'
down_revision: Union[str, None] = '341c5409aff5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ('telemetry_frames', 'telemetry_fixes', 'first_lat', 'first_lon', 'first_alt',
           'last_lat', 'last_lon', 'last_alt', 'track_length_m', 'distinct_positions',
           'telemetry_hz')
INTEGER_COLUMNS = ('telemetry_frames', 'telemetry_fixes', 'distinct_positions')
COLUMN_LIST = ", ".join(COLUMNS)


def upgrade() -> None:
    op.create_table('video_telemetry_summary',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.Integer(), nullable=False),
    sa.Column('telemetry_frames', sa.Integer(), nullable=True),
    sa.Column('telemetry_fixes', sa.Integer(), nullable=True),
    sa.Column('first_lat', sa.Float(), nullable=True),
    sa.Column('first_lon', sa.Float(), nullable=True),
    sa.Column('first_alt', sa.Float(), nullable=True),
    sa.Column('last_lat', sa.Float(), nullable=True),
    sa.Column('last_lon', sa.Float(), nullable=True),
    sa.Column('last_alt', sa.Float(), nullable=True),
    sa.Column('track_length_m', sa.Float(), nullable=True),
    sa.Column('distinct_positions', sa.Integer(), nullable=True),
    sa.Column('telemetry_hz', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['inspection_id'], ['inspections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('inspection_id')
    )
    op.execute(f"""
        INSERT INTO video_telemetry_summary (inspection_id, {COLUMN_LIST})
        SELECT id, {COLUMN_LIST} FROM inspections WHERE telemetry_frames IS NOT NULL
    """)
    for column in COLUMNS:
        op.drop_column('inspections', column)


def downgrade() -> None:
    for column in COLUMNS:
        kind = sa.Integer() if column in INTEGER_COLUMNS else sa.Float()
        op.add_column('inspections', sa.Column(column, kind, nullable=True))
    assignments = ", ".join(f"{column} = s.{column}" for column in COLUMNS)
    op.execute(f"""
        UPDATE inspections AS i SET {assignments}
        FROM video_telemetry_summary AS s WHERE s.inspection_id = i.id
    """)
    op.drop_table('video_telemetry_summary')
