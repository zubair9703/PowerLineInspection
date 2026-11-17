"""Tunables for one inspection run. Defaults are the notebook's values."""

from dataclasses import dataclass

# What a run inspects.
MEDIA_IMAGE = "image"
MEDIA_VIDEO = "video"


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

    # Tracker for the full-frame passes, an Ultralytics tracker config. None = no tracking.
    tracker: str | None = "botsort.yaml"

    # Geo HUD
    show_geo_hud: bool = True
    telemetry_max_stale_frames: int = 15  # (~0.5 s) oldest telemetry a frame may borrow

    # Circuit orientation
    sensor_width_mm: float = 7.47   # width of sensor the frame spans (ZH20T zoom, 1/1.7")
    min_depression_deg: float = 10.0  # a ray flatter than this is not projected
    min_circuit_separation_ratio: float = 1.2  # circuit separation / phase spacing, below
                                               # which two detections are one side's faces
    max_bearing_spread_deg: float = 15.0  # disagreement between phase levels still accepted
    min_track_frames: int = 10      # assigned frames a circuit track needs for one sector
    min_track_agreement: float = 0.9  # how closely their bearings must agree (1 = identical)

    # Component detection (image runs). The ML detector proposes boxes and the OpenAI
    # vision model corrects them and adds what was missed; its list is the final one.
    # `openai_model` picks the model of that family; Sol is one of them.
    component_detector: bool = True  # False = AI-only: the vision model works alone
    # The same for the circuits and phases of the tower image, where the vision model runs
    # after the circuit and phase model: True passes the model's circuits on to it.
    circuit_phase_detector: bool = True
    component_conf: float = 0.25    # lowest detector score passed on to the vision model
    openai_model: str = "gpt-6.1-sol"
    openai_effort: str = "medium"   # how hard the model thinks: low, medium, high, xhigh, max
    openai_service_tier: str = "default"  # or "fast", at twice the price
    openai_image_detail: str = "original"  # detail for pictures: original, high, low, auto
    openai_longest_edge: int = 3072  # px; pictures are shrunk to this on their longest side
    openai_max_view_requests: int = 2  # close-ups the model may ask for per image
    openai_max_turns: int = 12      # most model calls allowed for one image
    openai_request_timeout_s: float = 300  # how long to wait for one model call
    openai_transport_retries: int = 1  # retries after a network or rate-limit error

    # Image assignment: which circuit phase, earth peak or tower-body side each still
    # shows. The values are the ones the method was established with.
    max_lrf_distance_m: float = 150.0  # a longer rangefinder reading is not aimed at this tower
    tower_cluster_radius_m: float = 25.0  # rangefinder hits further from their median miss the tower
    tower_cluster_min_points: int = 3  # hits needed to locate the tower
    tower_radius_m: float = 20.0    # a point further from the tower belongs to something else
    side_min_m: float = 2.0         # closer to the reference axis, the side is unclear
    band_window_m: float = 1.5      # height window when looking for phase levels
    min_band_separation_m: float = 5.0  # phase levels are at least this far apart
    min_band_points: int = 3        # hardware observations a phase level needs
    band_half_width_m: float = 3.0  # allowance above the top and below the bottom phase
    max_off_axis_deg: float = 30.0  # camera yaw within this of the bearing to the tower
    # How far the middle phase keypoint may sit from the line through the other two, as a
    # fraction of their distance, for the phases to count as arranged in one line; from
    # the second value up they count as a triangle, and in between as unresolved.
    phase_line_max_ratio: float = 0.15
    phase_triangle_min_ratio: float = 0.30

    max_frames: int | None = None   # None = whole video
