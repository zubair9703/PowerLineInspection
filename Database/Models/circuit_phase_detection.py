"""One row per image of the tower: its circuits and their phase points, as the OpenAI
vision model finally gave them.

The circuit and phase model proposes the circuits and the vision model returns the final
list. The row keeps both apart: what the model proposed, where it was passed on, and what
the vision model returned. The final circuits are also what the image's row of
`frame_detections` holds, which is where the rest of the pipeline reads them.
"""

from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..base import Base


class CircuitPhaseDetection(Base):
    __tablename__ = "circuit_phase_detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_id: Mapped[int] = mapped_column(
        ForeignKey("inspection_media.id", ondelete="CASCADE"), unique=True)
    inspection_id: Mapped[str | None] = mapped_column(
        ForeignKey("inspections.inspection_id", ondelete="CASCADE"), index=True)
    image_id: Mapped[str] = mapped_column(String(255))

    # ML_AI: the phase model's circuits were passed on to the vision model, which
    # corrected them. AI_ONLY: the vision model found the circuits by itself.
    inference_mode: Mapped[str] = mapped_column(String(10))

    # One entry per circuit: {"class_id", "class_name", "bbox", "phase_keypoints"}, the
    # box as [x_min, y_min, x_max, y_max] and one {"x", "y"} for each of R, Y and B, in
    # pixels of the image. The phase model's also carry its `confidence` and
    # `keypoint_scores`; its list is null in AI_ONLY mode.
    ml_detections: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    openai_detections: Mapped[list] = mapped_column(JSONB)
    circuit_count: Mapped[int] = mapped_column(Integer)
    openai_message: Mapped[str] = mapped_column(Text)

    # The OpenAI model that ran and the tokens it consumed, for estimating the cost.
    openai_model: Mapped[str | None] = mapped_column(String(50))
    openai_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    openai_output_tokens: Mapped[int | None] = mapped_column(Integer)

    # The phase detection workflow the vision model ran in.
    workflow_id: Mapped[str | None] = mapped_column(String(255))
    run_id: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    media: Mapped["InspectionMedia"] = relationship(back_populates="circuit_phases")
