"""One row per video run: a summary of the flight track its telemetry describes.

Kept in a table of its own, apart from the run's own row. An image run has no track and
so no row here.
"""

from sqlalchemy import Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class VideoTelemetrySummary(Base):
    __tablename__ = "video_telemetry_summary"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), unique=True)

    # The inspection the media file belongs to. Null on the rows of runs made before
    # inspections had an ID.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)

    # How many telemetry samples the clip carries, and how many hold a usable position.
    telemetry_frames: Mapped[int | None] = mapped_column(Integer)
    telemetry_fixes: Mapped[int | None] = mapped_column(Integer)

    # Where the track starts and ends, and how far the camera travelled along it.
    first_lat: Mapped[float | None] = mapped_column(Float)
    first_lon: Mapped[float | None] = mapped_column(Float)
    first_alt: Mapped[float | None] = mapped_column(Float)
    last_lat: Mapped[float | None] = mapped_column(Float)
    last_lon: Mapped[float | None] = mapped_column(Float)
    last_alt: Mapped[float | None] = mapped_column(Float)
    track_length_m: Mapped[float | None] = mapped_column(Float)

    # The positioning receiver runs slower than the video, so consecutive frames repeat a
    # position: the number of distinct ones, and the rate that implies.
    distinct_positions: Mapped[int | None] = mapped_column(Integer)
    telemetry_hz: Mapped[float | None] = mapped_column(Float)

    media: Mapped["InspectionMedia"] = relationship(back_populates="telemetry_summary")
