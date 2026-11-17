"""Dataset-level activities: bringing an inspection dataset in, assigning its stills to
the tower once the models have run, and closing it.

The folder contract, the local copy and the routing of each file are the work of
`Inspection.Input_Ingestion.dataset`; the assignment of the stills that of
`Inspection.Image_Assignment`; the rows are the work of the database services.
"""

import json
from dataclasses import asdict
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

import settings
from Database.Models import STATUS_COMPLETED
from Database.Services import InspectionService, MediaService
from Database.session import session_scope
from Inspection.Image_Assignment.assignment import COMPONENT_KEYS, assign_images as assign
from Inspection.Image_Assignment.inspection_json import build_inspection, validate_inspection
from Inspection.Input_Ingestion.dataset import (COMPONENTS, IMAGE, RGB, TOWER_IMAGE, list_media,
                                                path_in_source, prepare_local_dataset)
from Inspection.Input_Ingestion.s3 import (prepare_s3_dataset, upload_output as upload,
                                           upload_runs as upload_run_folders)
from Inspection.config import PipelineConfig

from .dto import DatasetRequest
from .paths import run_path


@activity.defn
def prepare_dataset(params: DatasetRequest) -> str:
    """Check the dataset against the input contract and bring it to the local input
    directory, under its inspection ID. Returns the local folder.

    The source is an S3 path (s3://bucket/.../<dataset>), which is downloaded, or a
    folder on the server, which is copied. The hierarchy is checked at the source, so
    nothing is fetched from a dataset that breaks the contract. A complete local copy of
    the same source is reused. A dataset that cannot be used as it is fails without
    being retried.
    """
    target = settings.INPUT_DIR / params.inspection_id
    try:
        if params.source_path.startswith("s3://"):
            prepare_s3_dataset(params.source_path, target, settings.AWS_ACCESS_KEY_ID,
                               settings.AWS_SECRET_ACCESS_KEY)
        else:
            list_media(params.source_path)
            prepare_local_dataset(params.source_path, target)
    except (ValueError, PermissionError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    return str(target)


@activity.defn
def register_media(inspection_id: str, local_path: str) -> dict:
    """Record every media file of the local dataset, and say which are still to be run.

    Each file gets a row of its own, thermal media included, so all of it stays
    associated with the inspection. `pending` lists the files routed to a model whose
    run has not completed already: an inspection sent again after a failure does not
    repeat what succeeded. Zoomed images are routed to component detection only while
    it is switched on; otherwise they are recorded as not processed. An image of the
    tower also has its earth peaks located, and its circuits and phases checked by the
    vision model, while each of those is switched on.
    """
    media = list_media(local_path)
    for item in media:
        if item["route"] == COMPONENTS and not settings.COMPONENT_DETECTION_ENABLED:
            item["route"] = None
        tower_image = item["category"] == TOWER_IMAGE and item["spectrum"] == RGB
        item["detect_earth_peaks"] = settings.EARTH_PEAK_DETECTION_ENABLED and tower_image
        item["circuit_phase_agent"] = settings.CIRCUIT_PHASE_AGENT_ENABLED and tower_image

    with session_scope() as session:
        rows = InspectionService(session).register_media(inspection_id, local_path, media)
        pending = [item | {"media_id": row.id, "name": Path(item["media_path"]).name}
                   for item, row in zip(media, rows)
                   if item["route"] is not None and row.status != STATUS_COMPLETED]
    return {"media_total": len(media), "pending": pending}


@activity.defn
def assign_images(inspection_id: str) -> dict:
    """Assign the inspection's stills to the tower and write the inspection document.

    Reads what the models stored: the image of the tower with its tower, circuit, phase
    and earth-peak detections and telemetry, and every zoomed image with its telemetry
    and component detections. No model runs here. Two files are written:
    `Inspections.json`, the final document, to `output/<inspection id>/`, and
    `assignment_audit.json`, the evidence every still was placed on, to
    `runs/<inspection id>/`.

    The document names every image by its S3 path when the dataset came from S3, and
    by its file name alone otherwise; it holds no path on the backend's own disk. It
    carries the `from_to` the inspection was started with, or null when it had none.

    Nothing is written when no still has component detections, as when component
    detection is switched off: there is nothing to assign then. An inspection without a
    usable image of the tower fails, because no side of the tower can be named.
    """
    with session_scope() as session:
        inspection = InspectionService(session).get_inspection(inspection_id)
        media_service = MediaService(session)
        references, stills = [], []
        for media in inspection.media:
            if media.spectrum != RGB or media.category not in (TOWER_IMAGE, IMAGE):
                continue
            telemetry = media_service.get_image_telemetry(media.id)
            record = telemetry.record if telemetry else None
            image_path = path_in_source(media.media_path, inspection.local_path,
                                        inspection.source_path)
            if media.category == IMAGE:
                components = media_service.get_component_detection(media.id)
                stills.append({
                    "image_path": image_path, "width": media.width,
                    "height": media.height, "telemetry": record,
                    "detections": components.openai_detections if components else None})
            elif media.status == STATUS_COMPLETED:
                [frame] = media_service.get_frames(media.id, limit=1)
                peaks = media_service.get_earth_peak_detection(media.id)
                references.append({
                    "earth_peaks": peaks.earth_peaks if peaks else None,
                    "earth_peak_source": peaks and (
                        f"OpenAI vision model ({peaks.openai_model}) on the tower "
                        "reference image; no confidence is given"),
                    "image_path": image_path, "width": media.width,
                    "height": media.height, "telemetry": record,
                    "tower_boxes": frame.tower_boxes,
                    "tower_confidences": frame.tower_confidences,
                    "circuit_boxes": frame.circuit_boxes,
                    "circuit_confidences": frame.circuit_confidences,
                    "phase_keypoints": frame.phase_keypoints})
        tower_id = Path(inspection.source_path.rstrip("/")).name
        s3_path = (inspection.source_path.rstrip("/")
                   if inspection.source_path.startswith("s3://") else None)
        from_to = inspection.from_to

    if not any(still["detections"] is not None for still in stills):
        return {"result_path": None, "reason": "no still has component detections"}

    config = PipelineConfig()
    try:
        assignment = assign(references, stills, config)
        document = build_inspection(inspection_id, tower_id, tower_id.replace("_", " "),
                                    stills, assignment, s3_path, from_to)
        validate_inspection(document, [still["image_path"] for still in stills])
    except ValueError as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc

    frame = assignment["frame"]
    other_classes = sorted({d["class_name"] for still in stills
                            for d in still["detections"] or []
                            if d["class_name"] not in COMPONENT_KEYS})
    audit = {
        "inspection_id": inspection_id,
        "reference_image": assignment["reference"]["image_path"],
        "camera_yaw_deg": frame["yaw"],
        "picture_sides": frame["sides"],
        "circuits": [{key: circuit[key] for key in ("circuit_id", "picture_side",
                                                    "bearing_deg", "configuration")}
                     for circuit in frame["circuits"].values()],
        "phase_order_top_down": frame["phase_order"],
        "earth_peaks": frame["earth_peaks"],
        "tower_location": assignment["tower_location"],
        "phase_levels": assignment["phase_levels"],
        "levels_found": assignment["levels_found"],
        "hardware_reach_m": assignment["hardware_reach_m"],
        "classes_without_a_component": other_classes,
        "thresholds": {key: value for key, value in asdict(config).items()
                       if key in ("max_lrf_distance_m", "tower_cluster_radius_m",
                                  "tower_cluster_min_points", "tower_radius_m", "side_min_m",
                                  "band_window_m", "min_band_separation_m",
                                  "min_band_points", "band_half_width_m",
                                  "max_off_axis_deg", "phase_line_max_ratio",
                                  "phase_triangle_min_ratio", "sensor_width_mm")},
        "images": assignment["decisions"],
    }

    result_path = settings.OUTPUT_DIR / inspection_id / "Inspections.json"
    audit_path = settings.RUNS_DIR / inspection_id / "assignment_audit.json"
    for path in (result_path, audit_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(document, indent=2))
    audit_path.write_text(json.dumps(audit, indent=2))

    with session_scope() as session:
        InspectionService(session).save_result(inspection_id, str(result_path))
    return {"result_path": str(result_path),
            "image_counts": document["tower"]["summary"]["image_counts"]}


@activity.defn
def upload_output(params: DatasetRequest) -> dict:
    """Upload the inspection's final document to its dataset's folder in S3.

    Everything in `output/<inspection id>/` goes to `<dataset S3 path>/output/`. An
    inspection whose dataset came from a folder on the server has no S3 folder to upload
    to, and nothing is uploaded for it. A refused upload fails without being retried.
    """
    if not params.source_path.startswith("s3://"):
        return {"uploaded": [], "reason": "the dataset did not come from S3"}
    try:
        uploaded = upload(settings.OUTPUT_DIR / params.inspection_id, params.source_path,
                          settings.AWS_ACCESS_KEY_ID, settings.AWS_SECRET_ACCESS_KEY)
    except (ValueError, PermissionError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    return {"uploaded": uploaded}


@activity.defn
def upload_runs(params: DatasetRequest) -> dict:
    """Upload the working files of the inspection's runs to its dataset's folder in S3.

    Every media file that was run, video or image, has a run folder under `runs/` with
    what its models and steps wrote: detections, telemetry, the annotated video. The
    inspection has one too, with the assignment audit and the pages of the report. Each
    of these folders goes to `<dataset S3 path>/run/<folder name>/`.

    An inspection whose dataset came from a folder on the server has no S3 folder to
    upload to, and nothing is uploaded for it. A refused upload fails without being
    retried.
    """
    if not params.source_path.startswith("s3://"):
        return {"uploaded": 0, "reason": "the dataset did not come from S3"}
    with session_scope() as session:
        inspection = InspectionService(session).get_inspection(params.inspection_id)
        run_dirs = [run_path(media.id, media.media_path) for media in inspection.media]
    run_dirs.append(settings.RUNS_DIR / params.inspection_id)
    run_dirs = [directory for directory in run_dirs if directory.is_dir()]
    try:
        uploaded = upload_run_folders(run_dirs, params.source_path, settings.AWS_ACCESS_KEY_ID,
                                      settings.AWS_SECRET_ACCESS_KEY)
    except (ValueError, PermissionError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc
    return {"uploaded": len(uploaded), "run_folders": len(run_dirs),
            "folder": f"{params.source_path.rstrip('/')}/run/"}


@activity.defn
def finish_dataset(inspection_id: str, error: str | None) -> None:
    """Close the inspection: completed, or failed with what went wrong."""
    with session_scope() as session:
        InspectionService(session).finish_inspection(inspection_id, error)
