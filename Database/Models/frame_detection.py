"""One row per processed frame: the detections made on it.

The telemetry the frame was taken with is in a table of its own: `video_telemetry` for a
video's frames, `image_telemetry` for an image.
"""

from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class FrameDetection(Base):
    __tablename__ = "frame_detections"
    __table_args__ = (UniqueConstraint("media_id", "frame_index",
                                       name="uq_frame_detections_media_frame"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), index=True)

    # The inspection the media file belongs to. Null on the rows of runs made before
    # inspections had an ID.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    frame_index: Mapped[int] = mapped_column(Integer)

    # Geometry is variable-length per frame and always read as a unit, so it is stored
    # as JSONB rather than exploded into a third table of individual boxes.
    tower_count: Mapped[int] = mapped_column(Integer, default=0)
    circuit_count: Mapped[int] = mapped_column(Integer, default=0)
    tower_boxes: Mapped[list] = mapped_column(JSONB, default=list)
    circuit_boxes: Mapped[list] = mapped_column(JSONB, default=list)
    phase_keypoints: Mapped[list] = mapped_column(JSONB, default=list)

    # The models' scores, one per box in the same order. Null on rows stored before the
    # scores were kept.
    tower_confidences: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    circuit_confidences: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))

    # Track ids, one per box in the same order; an entry is null where a box is not part
    # of a track. The columns are null on rows stored before tracking.
    tower_ids: Mapped[list | None] = mapped_column(JSONB)
    circuit_ids: Mapped[list | None] = mapped_column(JSONB)

    # One entry per circuit box, in the same order: the compass sector of its tower the
    # circuit sits in, or why none could be assigned. Null on rows stored before this
    # was computed.
    circuit_assignments: Mapped[list | None] = mapped_column(JSONB)

    media: Mapped["InspectionMedia"] = relationship(back_populates="frames")
