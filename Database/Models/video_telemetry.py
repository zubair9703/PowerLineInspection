"""One row per video frame: the telemetry the frame was taken with.

Kept in a table of its own, apart from the detections made on the frame. The values a
frame is usually looked up by are columns; the full normalized record is kept beside
them. A frame with no telemetry sample of its own carries the closest earlier one, whose
own frame index is in the record.

Runs stored before telemetry records were kept have only a position and a speed per
frame; their rows have no record and no validation status.
"""

from sqlalchemy import Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class VideoTelemetry(Base):
    __tablename__ = "video_telemetry"
    __table_args__ = (UniqueConstraint("media_id", "frame_index",
                                       name="uq_video_telemetry_media_frame"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), index=True)

    # The inspection the media file belongs to. Null on the rows of runs made before
    # inspections had an ID.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    frame_index: Mapped[int] = mapped_column(Integer)

    # Seconds from the clip's first sample, by the device's own clock.
    timestamp_s: Mapped[float | None] = mapped_column(Float)
    validation_status: Mapped[str | None] = mapped_column(String(10))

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

    # m/s; vertical speed is positive upwards.
    ground_speed: Mapped[float | None] = mapped_column(Float)
    vertical_speed: Mapped[float | None] = mapped_column(Float)

    focal_length: Mapped[float | None] = mapped_column(Float)   # mm

    # The full normalized telemetry record the columns above were taken from.
    record: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))

    media: Mapped["InspectionMedia"] = relationship(back_populates="video_telemetry")
