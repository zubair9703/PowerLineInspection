"""One row per inspection: the dataset of media recorded at one tower.

`inspection_id` is the primary key, and the identifier the inspection is known by
everywhere: built from the tower, voltage, site and region
(`TOWER_2-400KV-SITE_B-KAMALANGA`), it is carried by every other table, and names the
dataset's local folder and its Temporal workflow.

Each media file of the dataset is a row of `inspection_media`, with the results of its
own run hanging on that row.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"
# Media that is kept with its inspection but goes to no model: thermal media, and zoomed
# images while component detection is switched off.
STATUS_NOT_PROCESSED = "not_processed"


class Inspection(Base):
    __tablename__ = "inspections"

    inspection_id: Mapped[str] = mapped_column(String(255), primary_key=True)

    # Where the dataset was given, and where its local copy is once it has been ingested.
    source_path: Mapped[str] = mapped_column(String(1024))
    local_path: Mapped[str | None] = mapped_column(String(1024))

    # The stretch of line the tower stands on, from where to where, as it was given with
    # the request. It is not worked out from anything, and is null when none was given.
    from_to: Mapped[str | None] = mapped_column(String(255))

    # The final inspection document, once the stills have been assigned to the tower.
    result_path: Mapped[str | None] = mapped_column(String(1024))

    # The inspection report for the client, a PDF made from that document.
    report_path: Mapped[str | None] = mapped_column(String(1024))

    workflow_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    media: Mapped[list["InspectionMedia"]] = relationship(
        back_populates="inspection", cascade="all, delete-orphan",
        order_by="InspectionMedia.id")
