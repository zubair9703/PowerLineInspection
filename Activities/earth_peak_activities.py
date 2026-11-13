"""Earth-peak detection on one image of the tower: the vision model, the sides of the
peaks, then the database.

Three activities, run in that order by the earth-peak workflow. Only the first is billed:
it sends the image to OpenAI. Errors a run cannot recover from by trying again -- a
missing key, an unusable knowledge folder, an answer that fails validation -- are raised
as non-retryable.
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
from Inspection.Earth_Peak_Detection.earth_peaks import (EarthPeakError, assign_directions,
                                                         detect_earth_peaks as detect)
from Inspection.config import PipelineConfig

from .dto import EarthPeakParams, EarthPeakPersistParams
from .paths import require_file, run_directory


@activity.defn
def detect_earth_peaks(params: EarthPeakParams) -> dict:
    """Locate the earth peaks on an image of the tower and write them to earth_peaks.json.

    The vision model is shown the image, the tower box the tower model found on it, and
    the earth-peak knowledge pack. An image on which it finds no peak is a result, not a
    failure.
    """
    require_file(params.image_path, "image not found")
    require_file(params.tower_detections_path, "tower detections not found")
    if not os.getenv("OPENAI_API_KEY"):
        raise ApplicationError("OPENAI_API_KEY is not set, so the vision model cannot be "
                               "called", non_retryable=True)

    with open(params.tower_detections_path) as handle:
        tower_boxes = json.loads(handle.readline())["tower_boxes"]
    try:
        knowledge = read_knowledge(settings.EARTH_PEAK_KNOWLEDGE_DIR)
        with OpenAI(max_retries=0) as client:
            result = detect(params.image_path, tower_boxes[0] if tower_boxes else None,
                            knowledge, PipelineConfig(), client)
    except (EarthPeakError, ValueError, AuthenticationError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc

    earth_peaks_path = run_directory(params.media_id, params.image_path) / "earth_peaks.json"
    earth_peaks_path.write_text(json.dumps(result, indent=2))
    return {"earth_peaks_path": str(earth_peaks_path), "points": len(result["points"])}


@activity.defn
def assign_earth_peak_directions(params: EarthPeakParams) -> dict:
    """Name the detected peaks and give each its side of the tower, in earth_peaks.json.

    A tower's single peak has no side. With two or more, each gets the compass side the
    camera's gimbal yaw puts it on; without telemetry they are told apart by picture side
    only.
    """
    earth_peaks_path = run_directory(params.media_id, params.image_path) / "earth_peaks.json"
    require_file(earth_peaks_path, "earth peaks not found")
    result = json.loads(earth_peaks_path.read_text())

    yaw = None
    if params.telemetry_path is not None:
        require_file(params.telemetry_path, "telemetry cache not found")
        with open(params.telemetry_path) as handle:
            yaw = json.loads(handle.readline())["gimbal"]["yaw"]

    result["camera_yaw_deg"] = yaw
    result["earth_peaks"] = assign_directions(result["points"], yaw)
    earth_peaks_path.write_text(json.dumps(result, indent=2))
    return {"earth_peaks_path": str(earth_peaks_path),
            "earth_peaks": [peak["earth_peak_id"] for peak in result["earth_peaks"]]}


@activity.defn
def persist_earth_peaks(params: EarthPeakPersistParams) -> int:
    """Store the earth peaks of an image in their table, with the workflow that found them."""
    require_file(params.earth_peaks_path, "earth peaks not found")
    result = json.loads(Path(params.earth_peaks_path).read_text())
    with session_scope() as session:
        MediaService(session).save_earth_peak_detection(
            params.media_id, result, params.workflow_id, params.run_id)
    return len(result["earth_peaks"])
