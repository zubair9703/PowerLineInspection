"""inspection id as primary id

The inspection ID (TOWER_2-400KV-SITE_B-KAMALANGA) becomes the primary key of
`inspections` and is carried by every other table as `inspection_id`:

- `inspection_datasets` becomes `inspections`, keyed by `inspection_id` (it was the
  `normalized_id` column beside a numeric key).
- The table of media files, until now called `inspections`, becomes `inspection_media`.
  Its numeric key is what the result tables now call `media_id`.
- Every result table gets `inspection_id`, filled from the media file its rows belong to.

Rows of runs made before inspections had an ID keep a null `inspection_id`.

Revision ID: 4b2a5697e9ce
Revises: 8938ed5aae78
Create Date: 2026-11-12 14:16:16.037056
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '4b2a5697e9ce'
down_revision: Union[str, None] = '8938ed5aae78'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RESULT_TABLES = ("frame_detections", "component_detections", "image_telemetry",
                 "video_telemetry", "video_telemetry_summary")

# (old name, new name) of the indexes on the column that becomes media_id.
INDEXES = (
    ("ix_frame_detections_inspection_id", "ix_frame_detections_media_id"),
    ("ix_video_telemetry_inspection_id", "ix_video_telemetry_media_id"),
)

# (table, old name, new name) of the unique constraints on that column.
UNIQUES = (
    ("frame_detections", "uq_frame_detections_inspection_frame", "uq_frame_detections_media_frame"),
    ("video_telemetry", "uq_video_telemetry_inspection_frame", "uq_video_telemetry_media_frame"),
    ("component_detections", "component_detections_inspection_id_key",
     "component_detections_media_id_key"),
    ("image_telemetry", "image_telemetry_inspection_id_key", "image_telemetry_media_id_key"),
    ("video_telemetry_summary", "video_telemetry_summary_inspection_id_key",
     "video_telemetry_summary_media_id_key"),
)


def upgrade() -> None:
    # The media table takes its own name, which frees `inspections` for the inspections.
    op.rename_table("inspections", "inspection_media")
    op.execute("ALTER SEQUENCE inspections_id_seq RENAME TO inspection_media_id_seq")
    op.execute("ALTER INDEX inspections_pkey RENAME TO inspection_media_pkey")
    op.execute("ALTER INDEX ix_inspections_status RENAME TO ix_inspection_media_status")
    op.execute("ALTER INDEX ix_inspections_workflow_id RENAME TO ix_inspection_media_workflow_id")

    # The inspections, known by their ID. The media rows take the ID in place of the number.
    op.rename_table("inspection_datasets", "inspections")
    op.alter_column("inspections", "normalized_id", new_column_name="inspection_id")
    op.add_column("inspection_media", sa.Column("inspection_id", sa.String(255), nullable=True))
    op.execute("UPDATE inspection_media m SET inspection_id = i.inspection_id "
               "FROM inspections i WHERE i.id = m.dataset_id")
    op.drop_constraint("inspections_dataset_id_fkey", "inspection_media", type_="foreignkey")
    op.drop_index("ix_inspections_dataset_id", table_name="inspection_media")
    op.drop_column("inspection_media", "dataset_id")

    op.drop_constraint("inspection_datasets_pkey", "inspections", type_="primary")
    op.drop_column("inspections", "id")
    op.drop_index("ix_inspection_datasets_normalized_id", table_name="inspections")
    op.create_primary_key("inspections_pkey", "inspections", ["inspection_id"])
    op.execute("ALTER INDEX ix_inspection_datasets_status RENAME TO ix_inspections_status")
    op.create_index("ix_inspection_media_inspection_id", "inspection_media", ["inspection_id"])
    op.create_foreign_key("inspection_media_inspection_id_fkey", "inspection_media",
                          "inspections", ["inspection_id"], ["inspection_id"],
                          ondelete="CASCADE")

    # The result tables: the number is the media file's, the inspection ID comes beside it.
    for table in RESULT_TABLES:
        op.alter_column(table, "inspection_id", new_column_name="media_id")
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {table}_inspection_id_fkey "
                   f"TO {table}_media_id_fkey")
    for old, new in INDEXES:
        op.execute(f"ALTER INDEX {old} RENAME TO {new}")
    for table, old, new in UNIQUES:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new}")
    for table in RESULT_TABLES:
        op.add_column(table, sa.Column("inspection_id", sa.String(255), nullable=True))
        op.execute(f"UPDATE {table} t SET inspection_id = m.inspection_id "
                   "FROM inspection_media m WHERE m.id = t.media_id")
        op.create_index(f"ix_{table}_inspection_id", table, ["inspection_id"])
        op.create_foreign_key(f"{table}_inspection_id_fkey", table, "inspections",
                              ["inspection_id"], ["inspection_id"], ondelete="CASCADE")


def downgrade() -> None:
    for table in RESULT_TABLES:
        op.drop_constraint(f"{table}_inspection_id_fkey", table, type_="foreignkey")
        op.drop_index(f"ix_{table}_inspection_id", table_name=table)
        op.drop_column(table, "inspection_id")
    for table, old, new in UNIQUES:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {new} TO {old}")
    for old, new in INDEXES:
        op.execute(f"ALTER INDEX {new} RENAME TO {old}")
    for table in RESULT_TABLES:
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {table}_media_id_fkey "
                   f"TO {table}_inspection_id_fkey")
        op.alter_column(table, "media_id", new_column_name="inspection_id")

    # The inspections go back to numbered rows with the ID beside the number.
    op.drop_constraint("inspection_media_inspection_id_fkey", "inspection_media",
                       type_="foreignkey")
    op.drop_index("ix_inspection_media_inspection_id", table_name="inspection_media")
    op.execute("ALTER INDEX ix_inspections_status RENAME TO ix_inspection_datasets_status")
    op.drop_constraint("inspections_pkey", "inspections", type_="primary")
    op.rename_table("inspections", "inspection_datasets")
    op.alter_column("inspection_datasets", "inspection_id", new_column_name="normalized_id")
    op.execute("ALTER TABLE inspection_datasets ADD COLUMN id SERIAL PRIMARY KEY")
    op.create_index("ix_inspection_datasets_normalized_id", "inspection_datasets",
                    ["normalized_id"], unique=True)

    op.add_column("inspection_media", sa.Column("dataset_id", sa.Integer(), nullable=True))
    op.execute("UPDATE inspection_media m SET dataset_id = d.id "
               "FROM inspection_datasets d WHERE d.normalized_id = m.inspection_id")
    op.drop_column("inspection_media", "inspection_id")

    op.execute("ALTER INDEX ix_inspection_media_workflow_id RENAME TO ix_inspections_workflow_id")
    op.execute("ALTER INDEX ix_inspection_media_status RENAME TO ix_inspections_status")
    op.execute("ALTER INDEX inspection_media_pkey RENAME TO inspections_pkey")
    op.execute("ALTER SEQUENCE inspection_media_id_seq RENAME TO inspections_id_seq")
    op.rename_table("inspection_media", "inspections")
    op.create_index("ix_inspections_dataset_id", "inspections", ["dataset_id"])
    op.create_foreign_key("inspections_dataset_id_fkey", "inspections", "inspection_datasets",
                          ["dataset_id"], ["id"], ondelete="CASCADE")
