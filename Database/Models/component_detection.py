"""One row per image inspected for components: the detection outputs.

Kept apart from the per-frame tower and circuit rows: component detection runs on zoomed
stills. The telemetry of the image is in `image_telemetry`, tied to the same inspection.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class ComponentDetection(Base):
    __tablename__ = "component_detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), unique=True)

    # The inspection the media file belongs to. Null on the rows of runs made before
    # inspections had an ID.
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    image_id: Mapped[str] = mapped_column(String(255))

    # ML_AI when the ML detector ran before the vision model, AI_ONLY when it did not.
    inference_mode: Mapped[str] = mapped_column(String(10))

    # Detections are {"class_id", "class_name", "bbox", "confidence"}, the box as
    # [x_min, y_min, x_max, y_max] in pixels of the original image. The ML detector's
    # list is kept unchanged for comparison and is NULL when it did not run. The final
    # list comes from the OpenAI vision model; Sol is one model of that family, so the
    # columns carry the family's name and `openai_model` says which model ran.
    ml_detections: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    openai_detections: Mapped[list] = mapped_column(JSONB)
    component_count: Mapped[int] = mapped_column(Integer)
    openai_message: Mapped[str] = mapped_column(Text)

    # The OpenAI model that ran (for example "gpt-6.1-sol") and the tokens it consumed,
    # for estimating the cost of the run. The cached tokens are the part of the input
    # tokens that OpenAI billed at its lower cached rate.
    openai_model: Mapped[str | None] = mapped_column(String(50))
    openai_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_output_tokens: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    media: Mapped["InspectionMedia"] = relationship(back_populates="components")
