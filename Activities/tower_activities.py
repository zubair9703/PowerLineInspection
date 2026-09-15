"""Stage 1: the tower detection model, run as an activity of its own."""

from temporalio import activity

import settings
from Inspection.Inferencing.pipeline import run_tower_detection
from Inspection.Model.loader import load_model, resolve_device
from Inspection.config import PipelineConfig

from .dto import TowerDetectionParams
from .paths import require_file, run_directory


@activity.defn
def detect_towers(params: TowerDetectionParams) -> dict:
    """Run the tower model over the clip, streaming its boxes to towers.jsonl.

    Heartbeats carry the frame index, so a worker that dies mid-clip is noticed in
    seconds rather than at the activity timeout.
    """
    require_file(params.video_path, "video not found")

    device = resolve_device(settings.INFERENCE_DEVICE)
    model = load_model(settings.TOWER_MODEL_PATH)
    config = PipelineConfig(max_frames=params.max_frames)
    detections_path = run_directory(params.inspection_id, params.video_path) / "towers.jsonl"

    summary = run_tower_detection(params.video_path, model, device, config, detections_path,
                                  on_progress=activity.heartbeat)
    summary["device"] = device
    return summary
