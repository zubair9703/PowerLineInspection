"""One row per media file of an inspection, and the run made on it.

`id` identifies the file and its run; the result tables refer to it as `media_id`.
`inspection_id` is the inspection the file belongs to.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base
from .inspection import STATUS_PENDING


class InspectionMedia(Base):
    __tablename__ = "inspection_media"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # The inspection the file belongs to, and where it sits in its dataset: the category
    # directory (Video, Tower_image or image) and the spectrum (RGB or Thermal). Null on
    # the rows of runs made before inspections had an ID, which were started from a
    # single uploaded file.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    category: Mapped[str | None] = mapped_column(String(20))
    spectrum: Mapped[str | None] = mapped_column(String(10))

    # What was inspected, and how it was started. media_type is "image" or "video".
    media_path: Mapped[str] = mapped_column(String(1024))
    media_type: Mapped[str] = mapped_column(String(10))
    workflow_id: Mapped[str | None] = mapped_column(String(255), index=True)
    run_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    device: Mapped[str | None] = mapped_column(String(20))

    # Media properties, from the probe. An image has one frame and no fps.
    fps: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    frame_count: Mapped[int | None] = mapped_column(Integer)

    # Detection totals.
    frames_processed: Mapped[int | None] = mapped_column(Integer)
    frames_with_tower: Mapped[int | None] = mapped_column(Integer)
    tower_detections: Mapped[int | None] = mapped_column(Integer)
    circuit_detections: Mapped[int | None] = mapped_column(Integer)

    # Artifacts and outcome. output_path is the annotated video; only a video is
    # annotated, so it is null for an image.
    output_path: Mapped[str | None] = mapped_column(String(1024))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    inspection: Mapped["Inspection | None"] = relationship(back_populates="media")
    frames: Mapped[list["FrameDetection"]] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    components: Mapped["ComponentDetection | None"] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    earth_peaks: Mapped["EarthPeakDetection | None"] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    circuit_phases: Mapped["CircuitPhaseDetection | None"] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    image_telemetry: Mapped["ImageTelemetry | None"] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    video_telemetry: Mapped[list["VideoTelemetry"]] = relationship(
        back_populates="media", cascade="all, delete-orphan")
    telemetry_summary: Mapped["VideoTelemetrySummary | None"] = relationship(
        back_populates="media", cascade="all, delete-orphan")
