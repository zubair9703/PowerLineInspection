"""One row per inspection run."""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_FAILED = "failed"


class Inspection(Base):
    __tablename__ = "inspections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # What was inspected, and how it was started.
    video_path: Mapped[str] = mapped_column(String(1024))
    source_geojson_path: Mapped[str] = mapped_column(String(1024))
    workflow_id: Mapped[str | None] = mapped_column(String(255), index=True)
    run_id: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING, index=True)
    device: Mapped[str | None] = mapped_column(String(20))

    # Video properties, from the probe.
    fps: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    frame_count: Mapped[int | None] = mapped_column(Integer)

    # Detection totals.
    frames_processed: Mapped[int | None] = mapped_column(Integer)
    frames_with_tower: Mapped[int | None] = mapped_column(Integer)
    tower_detections: Mapped[int | None] = mapped_column(Integer)
    circuit_detections: Mapped[int | None] = mapped_column(Integer)

    # Telemetry summary, from the clip's own djmd track.
    telemetry_frames: Mapped[int | None] = mapped_column(Integer)
    telemetry_fixes: Mapped[int | None] = mapped_column(Integer)
    first_lat: Mapped[float | None] = mapped_column(Float)
    first_lon: Mapped[float | None] = mapped_column(Float)
    first_alt: Mapped[float | None] = mapped_column(Float)
    last_lat: Mapped[float | None] = mapped_column(Float)
    last_lon: Mapped[float | None] = mapped_column(Float)
    last_alt: Mapped[float | None] = mapped_column(Float)
    track_length_m: Mapped[float | None] = mapped_column(Float)
    source_distance_start_m: Mapped[float | None] = mapped_column(Float)
    source_distance_end_m: Mapped[float | None] = mapped_column(Float)
    distinct_positions: Mapped[int | None] = mapped_column(Integer)
    telemetry_hz: Mapped[float | None] = mapped_column(Float)

    # Artifacts and outcome.
    output_video_path: Mapped[str | None] = mapped_column(String(1024))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    frames: Mapped[list["FrameDetection"]] = relationship(
        back_populates="inspection", cascade="all, delete-orphan")
