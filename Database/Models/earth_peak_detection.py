"""One row per image of the tower: the earth peaks found on it.

The peaks are located by the OpenAI vision model on the whole-tower image, after the
tower, circuits and phases have been detected on it. The row keeps what was found, the
side each peak was given, the tokens the model consumed, and the workflow that produced
it.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class EarthPeakDetection(Base):
    __tablename__ = "earth_peak_detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), unique=True)
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    image_id: Mapped[str] = mapped_column(String(255))

    # One entry per peak, from the picture's left to its right: {"earth_peak_id", "x",
    # "y", "picture_side", "direction", "bearing_deg"}. x and y are pixels of the image.
    # A tower's single peak has no side; with two or more, each has the compass side of
    # the tower it is on, worked out from the camera yaw below.
    earth_peaks: Mapped[list] = mapped_column(JSONB)
    earth_peak_count: Mapped[int] = mapped_column(Integer)
    camera_yaw_deg: Mapped[float | None] = mapped_column(Float)
    openai_message: Mapped[str] = mapped_column(Text)

    # The OpenAI model that ran and the tokens it consumed, for estimating the cost.
    openai_model: Mapped[str | None] = mapped_column(String(50))
    openai_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_output_tokens: Mapped[int | None] = mapped_column(Integer)

    # The child workflow that detected the peaks.
    workflow_id: Mapped[str | None] = mapped_column(String(255))
    run_id: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    media: Mapped["InspectionMedia"] = relationship(back_populates="earth_peaks")
