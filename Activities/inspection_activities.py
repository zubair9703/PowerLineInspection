"""Run-level activities: the steps around the two model passes.

Each activity delegates to an Inspection module or the database service rather than
holding logic of its own. The models themselves live in their own activity modules.
"""

import json
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

import settings
from Database.Services import InspectionService
from Database.session import session_scope
from Inspection.Geolocation_Meta_Data_Extraction.geodesy import read_source
from Inspection.Geolocation_Meta_Data_Extraction.pose import CameraTrack
from Inspection.Geolocation_Meta_Data_Extraction.telemetry import load_camera_track
from Inspection.Inferencing.pipeline import probe_video as probe
from Inspection.Model.loader import resolve_device

from .dto import PersistParams, RunStarted, TelemetryParams
from .paths import require_file, run_directory


@activity.defn
def mark_running(params: RunStarted) -> None:
    """Open the run, recording the device it will be inferred on.

    Resolved here rather than passed in, so the row names the real device from the start
    instead of the word "auto".
    """
    with session_scope() as session:
        InspectionService(session).mark_running(
            params.inspection_id, params.workflow_id, params.run_id,
            resolve_device(settings.INFERENCE_DEVICE))


@activity.defn
def probe_video(inspection_id: int, video_path: str) -> dict:
    require_file(video_path, "video not found")
    properties = probe(video_path)
    with session_scope() as session:
        InspectionService(session).save_video_properties(inspection_id, properties)
    return properties


@activity.defn
def extract_telemetry(params: TelemetryParams) -> dict:
    """Parse the clip's djmd track, store the summary, and cache the track for the HUD.

    A clip without a track fails the run: the alternative -- holding one fixed point for
    the whole clip -- produces a HUD whose source distance and bearing never change,
    which looks like a working readout and is not one.
    """
    require_file(params.video_path, "video not found")
    require_file(params.source_geojson_path, "source location not found")

    try:
        fixes = load_camera_track(params.video_path)
    except ValueError as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    if not fixes:
        raise ApplicationError(
            f"{Path(params.video_path).name} carries no djmd telemetry track. There is no "
            "camera location fallback by design -- use a clip that has one (any _Z or _T).",
            non_retryable=True)

    _, source_lon, source_lat, _ = read_source(params.source_geojson_path)
    track = CameraTrack(fixes, params.fps, source_lat, source_lon)
    summary = track.summary()

    track_path = run_directory(params.inspection_id, params.video_path) / "telemetry.json"
    track_path.write_text(json.dumps(fixes))

    with session_scope() as session:
        InspectionService(session).save_telemetry_summary(params.inspection_id, summary)
    return {"summary": summary, "track_path": str(track_path)}


@activity.defn
def persist_results(params: PersistParams) -> int:
    """Write the per-frame detections and the run totals in one transaction."""
    require_file(params.detections_path, "detections file not found")
    with open(params.detections_path) as handle:
        records = [json.loads(line) for line in handle if line.strip()]

    with session_scope() as session:
        return InspectionService(session).save_results(
            params.inspection_id, params.detection_summary, records)


@activity.defn
def mark_failed(inspection_id: int, error: str) -> None:
    with session_scope() as session:
        InspectionService(session).mark_failed(inspection_id, error)
