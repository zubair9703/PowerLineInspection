"""One row per processed frame: camera pose and the detections drawn on it."""

from sqlalchemy import Boolean, Float, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class FrameDetection(Base):
    __tablename__ = "frame_detections"
    __table_args__ = (UniqueConstraint("inspection_id", "frame_index",
                                       name="uq_frame_detections_inspection_frame"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inspection_id: Mapped[int] = mapped_column(
        ForeignKey("inspections.id", ondelete="CASCADE"), index=True)
    frame_index: Mapped[int] = mapped_column(Integer)

    # Camera pose for this frame, from the clip's telemetry.
    camera_lat: Mapped[float | None] = mapped_column(Float)
    camera_lon: Mapped[float | None] = mapped_column(Float)
    camera_alt: Mapped[float | None] = mapped_column(Float)
    course_deg: Mapped[float | None] = mapped_column(Float)
    speed_ms: Mapped[float | None] = mapped_column(Float)
    course_solved: Mapped[bool | None] = mapped_column(Boolean)

    # Where the source sits relative to that pose.
    source_distance_m: Mapped[float | None] = mapped_column(Float)
    source_bearing_deg: Mapped[float | None] = mapped_column(Float)
    source_relative_deg: Mapped[float | None] = mapped_column(Float)

    # Geometry is variable-length per frame and always read as a unit, so it is stored
    # as JSONB rather than exploded into a third table of individual boxes.
    tower_count: Mapped[int] = mapped_column(Integer, default=0)
    circuit_count: Mapped[int] = mapped_column(Integer, default=0)
    tower_boxes: Mapped[list] = mapped_column(JSONB, default=list)
    circuit_boxes: Mapped[list] = mapped_column(JSONB, default=list)
    phase_keypoints: Mapped[list] = mapped_column(JSONB, default=list)

    inspection: Mapped["Inspection"] = relationship(back_populates="frames")
