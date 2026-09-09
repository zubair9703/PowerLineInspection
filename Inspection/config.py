"""Tunables for one inspection run. Defaults are the notebook's values."""

from dataclasses import dataclass


@dataclass
class PipelineConfig:
    tower_conf: float = 0.25
    phase_conf: float = 0.25
    kpt_conf: float = 0.5           # per-keypoint score below which a phase is not drawn

    # Stage-2 wiring: gate a full-frame pose pass by the tower boxes, or run one pass
    # per padded tower crop and shift the results back to the full frame.
    gate_circuits_by_tower: bool = True
    phases_on_tower_crops: bool = False
    crop_pad: int = 20              # px of context added around a tower box before cropping

    # Geo HUD
    show_geo_hud: bool = True
    course_window: int = 30         # frames (~1 s) over which direction of travel is measured
    course_min_m: float = 1.0       # displacement below this is stationary: hold, do not guess
    initial_yaw: float | None = None  # course held before the aircraft first moves

    max_frames: int | None = None   # None = whole video
