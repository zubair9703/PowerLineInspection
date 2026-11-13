"""Run-level activities: the steps around the tower and phase model passes.

Each activity delegates to an Inspection module or the database service rather than
holding logic of its own. The models themselves live in their own activity modules.
"""

import json
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

import settings
from Database.Services import MediaService
from Database.session import session_scope
from Inspection.Geolocation_Meta_Data_Extraction.pose import CameraTrack
from Inspection.Geolocation_Meta_Data_Extraction.telemetry import extract_telemetry as extract
from Inspection.Inferencing.pipeline import probe_media as probe, run_merge
from Inspection.Model.loader import resolve_device
from Inspection.config import MEDIA_VIDEO, PipelineConfig

from .dto import MergeParams, PersistParams, RunStarted, TelemetryParams
from .paths import require_file, run_directory


@activity.defn
def mark_running(params: RunStarted) -> None:
    """Open the run, recording the device it will be inferred on.

    Resolved here rather than passed in, so the row names the real device from the start
    instead of the word "auto".
    """
    with session_scope() as session:
        MediaService(session).mark_running(
            params.media_id, params.workflow_id, params.run_id,
            resolve_device(settings.INFERENCE_DEVICE))


@activity.defn
def probe_media(media_id: int, media_path: str, media_type: str) -> dict:
    """Store the media's dimensions and frame count. An image has one frame and no fps."""
    require_file(media_path, f"{media_type} not found")
    properties = probe(media_path, media_type)
    with session_scope() as session:
        MediaService(session).save_media_properties(media_id, properties)
    return properties


@activity.defn
def extract_telemetry(params: TelemetryParams) -> dict:
    """Extract the telemetry of the video or image, and cache the records.

    The media's own telemetry is used when it carries any. When it carries none, the
    JSON telemetry file beside it is read instead, where there is one.

    Two files are written to the run directory: `telemetry.jsonl`, one normalized record
    per frame (one in all for an image), and `telemetry.json`, which describes the media,
    the device, and the source and units of every field.

    A video with neither a telemetry track nor a telemetry file fails the run: there is
    no camera position or heading to record for its frames, and none is made up in their
    place. An image with neither is not an error; it is inspected without telemetry.

    A telemetry file has to describe this media: the circuits' directions are worked out
    from pixel positions measured against its width and height. A file for a frame of
    another size fails the run rather than giving directions from the wrong geometry.
    """
    require_file(params.media_path, f"{params.media_type} not found")
    is_video = params.media_type == MEDIA_VIDEO
    name = Path(params.media_path).name

    try:
        telemetry = extract(params.media_path, params.media_type, str(params.media_id),
                            params.telemetry_path)
    except ValueError as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    frames = telemetry.pop("frames")
    if not frames:
        if is_video:
            raise ApplicationError(
                f"{name} carries no djmd telemetry track and has no telemetry file "
                f"({Path(name).stem}.telemetry.json) beside it, so there is no camera "
                "position or heading for its frames", non_retryable=True)
        return {"summary": {}, "telemetry_path": None}

    media = telemetry["media"]
    if media["telemetry_file"] and (media["width"], media["height"]) != (params.width,
                                                                         params.height):
        raise ApplicationError(
            f"{media['telemetry_file']} is for a {media['width']}x{media['height']} frame, "
            f"but {name} is {params.width}x{params.height}", non_retryable=True)

    # The run summary describes a flight track, which only a video has.
    summary = CameraTrack(frames, params.fps).summary() if is_video else {}

    directory = run_directory(params.media_id, params.media_path)
    telemetry_path = directory / "telemetry.jsonl"
    with open(telemetry_path, "w") as handle:
        for frame in frames:
            handle.write(json.dumps(frame) + "\n")
    (directory / "telemetry.json").write_text(json.dumps(telemetry, indent=2))

    if summary:
        with session_scope() as session:
            MediaService(session).save_telemetry_summary(params.media_id, summary)
    return {"summary": summary, "telemetry_path": str(telemetry_path)}


@activity.defn
def merge_detections(params: MergeParams) -> dict:
    """Join the models' results into detections.jsonl, one record per frame.

    With telemetry, each record also carries the frame's camera pose and each circuit
    its compass sector. Without it (an image that carries none and has no telemetry
    file beside it), those are left empty.
    """
    require_file(params.tower_detections_path, "tower detections not found")
    require_file(params.phase_detections_path, "phase detections not found")

    config = PipelineConfig()
    track = None
    if params.telemetry_path is not None:
        require_file(params.telemetry_path, "telemetry cache not found")
        with open(params.telemetry_path) as handle:
            records = [json.loads(line) for line in handle if line.strip()]
        # A record without a position cannot place the camera, so it gives no track.
        if any(record["validation_status"] != "invalid" for record in records):
            track = CameraTrack(records, None, config.telemetry_max_stale_frames)

    detections_path = run_directory(params.media_id, params.media_path) / "detections.jsonl"
    return run_merge(params.tower_detections_path, params.phase_detections_path, track,
                     detections_path, config)


@activity.defn
def persist_results(params: PersistParams) -> int:
    """Write the per-frame detections, the telemetry and the run totals in one transaction.

    Telemetry goes into a table of its own: one row per frame for a video, one row for an
    image. An image's row holds its frame's record, whether that came from the image
    itself or from the telemetry file beside it.
    """
    require_file(params.detections_path, "detections file not found")
    with open(params.detections_path) as handle:
        records = [json.loads(line) for line in handle if line.strip()]

    with session_scope() as session:
        service = MediaService(session)
        if params.media_type == MEDIA_VIDEO:
            service.save_video_telemetry(params.media_id, records)
        elif records[0].get("telemetry") is not None:
            service.save_image_telemetry(params.media_id, records[0]["telemetry"])
        return service.save_results(params.media_id, params.detection_summary, records)


@activity.defn
def mark_failed(media_id: int, error: str) -> None:
    with session_scope() as session:
        MediaService(session).mark_failed(media_id, error)
