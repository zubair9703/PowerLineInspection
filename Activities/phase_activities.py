"""Stage 2: the circuit and phase keypoint model, run as an activity of its own, and the
vision model's check of its circuits on an image of the tower.

The model reads the stage-1 boxes from the file the tower activity wrote rather than
taking them as a payload: a full clip carries thousands of boxes.

The check is hosted by OpenAI, so it sends the image there and is billed. Errors a run
cannot recover from by trying again -- a missing key, an unusable knowledge folder, a
result that fails validation -- are raised as non-retryable.
"""

import json
import os
from pathlib import Path

from openai import AuthenticationError, OpenAI
from temporalio import activity
from temporalio.exceptions import ApplicationError

import settings
from Database.Services import MediaService
from Database.session import session_scope
from Inspection.Circuit_Phase_Detection.circuit_phases import detect_circuit_phases, to_phase_frame
from Inspection.Component_Detection.knowledge import read_knowledge
from Inspection.Inferencing.pipeline import run_phase_detection
from Inspection.Model.loader import load_model, resolve_device
from Inspection.config import MEDIA_IMAGE, PipelineConfig

from .dto import CircuitPhasePersistParams, PhaseDetectionParams
from .paths import require_file, run_directory


@activity.defn
def detect_phases(params: PhaseDetectionParams) -> dict:
    """Run the phase model over the image or video, streaming its results to phases.jsonl."""
    require_file(params.media_path, f"{params.media_type} not found")
    require_file(params.tower_detections_path, "tower detections not found")

    device = resolve_device(settings.INFERENCE_DEVICE)
    model = load_model(settings.PHASE_MODEL_PATH)
    config = PipelineConfig(max_frames=params.max_frames)
    if params.media_type == MEDIA_IMAGE:
        config.tracker = None       # a single frame has nothing to track
    detections_path = run_directory(params.media_id, params.media_path) / "phases.jsonl"

    summary = run_phase_detection(params.media_path, params.media_type, model, device,
                                  config, params.tower_detections_path, detections_path,
                                  on_progress=activity.heartbeat)
    summary["device"] = device
    return summary


@activity.defn
def check_circuit_phases(params: PhaseDetectionParams) -> dict:
    """Have the vision model give the final circuits and phase points of an image of the
    tower, after the phase model.

    The vision model is shown the image, the box of the tower the tower model is most
    sure of, the circuit and phase knowledge pack and, unless the configuration leaves
    them out, the circuits the phase model wrote to phases.jsonl. That file is left as it
    is. Two files are written beside it: circuit_phases.json, the whole result with the
    model's circuits and the final ones apart, and phases_openai.jsonl, the final
    circuits in the form of phases.jsonl, which is what the run goes on with.
    Heartbeats are sent after every vision-model call.
    """
    require_file(params.media_path, "image not found")
    require_file(params.tower_detections_path, "tower detections not found")
    directory = run_directory(params.media_id, params.media_path)
    require_file(directory / "phases.jsonl", "phase detections not found")
    if not os.getenv("OPENAI_API_KEY"):
        raise ApplicationError("OPENAI_API_KEY is not set, so the vision model cannot be "
                               "called", non_retryable=True)

    with open(params.tower_detections_path) as handle:
        towers = json.loads(handle.readline())
    scores = towers.get("tower_confidences") or [0] * len(towers["tower_boxes"])
    tower_box = max(zip(scores, towers["tower_boxes"]))[1] if towers["tower_boxes"] else None

    config = PipelineConfig()
    phase_frame = None
    if config.circuit_phase_detector:
        with open(directory / "phases.jsonl") as handle:
            phase_frame = json.loads(handle.readline())
    try:
        knowledge = read_knowledge(settings.CIRCUIT_PHASE_KNOWLEDGE_DIR)
        with OpenAI(max_retries=0) as client:
            result = detect_circuit_phases(params.media_path, tower_box, phase_frame, knowledge,
                                           config, client, on_progress=activity.heartbeat)
    except (ValueError, AuthenticationError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc

    circuits = result["openai_output"]["detections"]
    result_path, detections_path = directory / "circuit_phases.json", directory / "phases_openai.jsonl"
    result_path.write_text(json.dumps(result, indent=2))
    detections_path.write_text(json.dumps(to_phase_frame(circuits)) + "\n")
    return {
        "result_path": str(result_path),
        "detections_path": str(detections_path),
        "inference_mode": result["inference_mode"],
        "circuit_detections": len(circuits),
        "openai_input_tokens": result["openai_usage"]["input_tokens"],
        "openai_cached_input_tokens": result["openai_usage"]["cached_input_tokens"],
        "openai_output_tokens": result["openai_usage"]["output_tokens"],
    }


@activity.defn
def persist_circuit_phases(params: CircuitPhasePersistParams) -> int:
    """Store the vision model's circuits of an image in their table, with the workflow
    they were found in."""
    require_file(params.result_path, "circuit and phase result not found")
    result = json.loads(Path(params.result_path).read_text())
    with session_scope() as session:
        MediaService(session).save_circuit_phase_detection(
            params.media_id, result, params.workflow_id, params.run_id)
    return len(result["openai_output"]["detections"])
