"""One row per still or zoomed image: the telemetry the image was taken with.

Kept in a table of its own, apart from the per-frame telemetry of the tower and circuit
rows and apart from the component detections made on the image. The values an image is
usually looked up by are columns; the full normalized record is kept beside them.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class ImageTelemetry(Base):
    __tablename__ = "image_telemetry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), unique=True)

    # The inspection the media file belongs to. Null on the rows of runs made before
    # inspections had an ID.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)

    # When the camera took the image, as it wrote it. Null when the record has no
    # capture time, as with a record taken from a video frame.
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validation_status: Mapped[str] = mapped_column(String(10))

    # Where the camera was. `altitude` is the absolute altitude of the position fix and
    # `relative_altitude` the height above the takeoff point.
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    altitude: Mapped[float | None] = mapped_column(Float)
    relative_altitude: Mapped[float | None] = mapped_column(Float)

    # Aircraft and gimbal angles in degrees; heading and yaw clockwise from north. The
    # gimbal's are the direction the camera looks.
    flight_heading: Mapped[float | None] = mapped_column(Float)
    flight_pitch: Mapped[float | None] = mapped_column(Float)
    flight_roll: Mapped[float | None] = mapped_column(Float)
    gimbal_yaw: Mapped[float | None] = mapped_column(Float)
    gimbal_pitch: Mapped[float | None] = mapped_column(Float)
    gimbal_roll: Mapped[float | None] = mapped_column(Float)

    # The laser rangefinder's aimed target: its distance in metres, whether the reading
    # was valid, and the target's own position.
    rangefinder_distance: Mapped[float | None] = mapped_column(Float)
    rangefinder_valid: Mapped[bool | None] = mapped_column(Boolean)
    target_latitude: Mapped[float | None] = mapped_column(Float)
    target_longitude: Mapped[float | None] = mapped_column(Float)
    target_altitude: Mapped[float | None] = mapped_column(Float)

    focal_length: Mapped[float | None] = mapped_column(Float)   # mm

    # The full normalized telemetry record the columns above were taken from.
    record: Mapped[dict] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    media: Mapped["InspectionMedia"] = relationship(back_populates="image_telemetry")
