"""Component detection on one image: its telemetry, then the ML detector and the vision
model, then the database.

Three activities, run in that order by the component workflow. The telemetry is read from
the still itself and costs nothing. The vision model is hosted by OpenAI, so detection
sends the image there and is billed for it. Errors a run cannot recover from by trying
again -- a missing key, an unusable knowledge folder, a result that fails validation --
are raised as non-retryable.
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
from Inspection.Component_Detection.knowledge import read_knowledge
from Inspection.Component_Detection.pipeline import run_component_detection
from Inspection.Component_Detection.openai_agent import ComponentError
from Inspection.Geolocation_Meta_Data_Extraction.telemetry import extract_telemetry
from Inspection.Model.loader import load_model, resolve_device
from Inspection.config import MEDIA_IMAGE, PipelineConfig

from .dto import ComponentDetectionParams, ComponentPersistParams
from .paths import require_file, run_directory


@activity.defn
def extract_image_telemetry(params: ComponentDetectionParams) -> dict:
    """Extract the telemetry a still or zoomed image carries, to component_telemetry.json.

    It is read from the image's own metadata, with the same extraction a video goes
    through, or from the telemetry file beside the image when it carries none, and is
    stored with the components found on the image. An image with neither is not an
    error: the path returned is None.
    """
    require_file(params.image_path, "image not found")
    try:
        telemetry = extract_telemetry(params.image_path, MEDIA_IMAGE,
                                      str(params.media_id), params.telemetry_path)
    except ValueError as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    if not telemetry["frames"]:
        return {"telemetry_path": None}

    directory = run_directory(params.media_id, params.image_path)
    telemetry_path = directory / "component_telemetry.json"
    telemetry_path.write_text(json.dumps(telemetry["frames"][0], indent=2))
    return {"telemetry_path": str(telemetry_path)}


@activity.defn
def detect_components(params: ComponentDetectionParams) -> dict:
    """Detect the components of an image and write the result to components.json.

    The ML detector runs first when it is enabled, and the vision model always runs: it
    returns the complete final list. Heartbeats are sent after every vision-model call.
    """
    require_file(params.image_path, "image not found")
    if not os.getenv("OPENAI_API_KEY"):
        raise ApplicationError("OPENAI_API_KEY is not set, so the vision model cannot be "
                               "called", non_retryable=True)

    config = PipelineConfig()
    device = resolve_device(settings.INFERENCE_DEVICE)
    try:
        knowledge = read_knowledge(settings.COMPONENT_KNOWLEDGE_DIR)
        model = None
        if config.component_detector:
            require_file(settings.COMPONENT_MODEL_PATH, "component model not found")
            model = load_model(settings.COMPONENT_MODEL_PATH)
        with OpenAI(max_retries=0) as client:
            result = run_component_detection(params.image_path, knowledge, model, device,
                                             config, client, on_progress=activity.heartbeat)
    except (ComponentError, ValueError, AuthenticationError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc

    components_path = run_directory(params.media_id, params.image_path) / "components.json"
    components_path.write_text(json.dumps(result, indent=2))
    return {
        "components_path": str(components_path),
        "inference_mode": result["inference_mode"],
        "component_detections": len(result["openai_output"]["detections"]),
        "openai_input_tokens": result["openai_usage"]["input_tokens"],
        "openai_cached_input_tokens": result["openai_usage"]["cached_input_tokens"],
        "openai_output_tokens": result["openai_usage"]["output_tokens"],
    }


@activity.defn
def persist_components(params: ComponentPersistParams) -> None:
    """Store an image's components and its telemetry, and complete its run, in one
    transaction. Each goes into a table of its own."""
    require_file(params.components_path, "component detections not found")
    components = json.loads(Path(params.components_path).read_text())
    telemetry = None
    if params.telemetry_path is not None:
        require_file(params.telemetry_path, "component telemetry not found")
        telemetry = json.loads(Path(params.telemetry_path).read_text())

    with session_scope() as session:
        service = MediaService(session)
        service.save_component_detection(params.media_id, components)
        if telemetry is not None:
            service.save_image_telemetry(params.media_id, telemetry)
        service.mark_completed(params.media_id)
