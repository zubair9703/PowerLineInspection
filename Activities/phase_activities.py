"""Stage 2: the circuit and phase keypoint model, run as an activity of its own.

It reads the stage-1 boxes from the file the tower activity wrote rather than taking
them as a payload: a full clip carries thousands of boxes.
"""

from temporalio import activity

import settings
from Inspection.Inferencing.pipeline import run_phase_detection
from Inspection.Model.loader import load_model, resolve_device
from Inspection.config import PipelineConfig

from .dto import PhaseDetectionParams
from .paths import require_file, run_directory


@activity.defn
def detect_phases(params: PhaseDetectionParams) -> dict:
    """Run the phase model over the clip, streaming its results to phases.jsonl."""
    require_file(params.video_path, "video not found")
    require_file(params.tower_detections_path, "tower detections not found")

    device = resolve_device(settings.INFERENCE_DEVICE)
    model = load_model(settings.PHASE_MODEL_PATH)
    config = PipelineConfig(max_frames=params.max_frames)
    detections_path = run_directory(params.inspection_id, params.video_path) / "phases.jsonl"

    summary = run_phase_detection(params.video_path, model, device, config,
                                  params.tower_detections_path, detections_path,
                                  on_progress=activity.heartbeat)
    summary["device"] = device
    return summary
