"""Detection visualisation: both models' results and the geo HUD drawn onto the clip."""

import json
from pathlib import Path

from temporalio import activity

import settings
from Inspection.Geolocation_Meta_Data_Extraction.geodesy import read_source
from Inspection.Geolocation_Meta_Data_Extraction.pose import CameraTrack
from Inspection.Inferencing.pipeline import run_annotation
from Inspection.config import PipelineConfig

from .dto import AnnotationParams
from .paths import require_file, run_directory


@activity.defn
def annotate_video(params: AnnotationParams) -> dict:
    """Write the annotated video and the merged per-frame detections.

    The merged records carry the camera pose alongside the geometry from both models;
    they are what the persistence step reads.
    """
    require_file(params.video_path, "video not found")
    require_file(params.track_path, "telemetry cache not found")
    require_file(params.tower_detections_path, "tower detections not found")
    require_file(params.phase_detections_path, "phase detections not found")

    fixes = [tuple(f) if f else None for f in json.loads(Path(params.track_path).read_text())]
    _, source_lon, source_lat, _ = read_source(params.source_geojson_path)

    config = PipelineConfig(max_frames=params.max_frames)
    track = CameraTrack(fixes, params.fps, source_lat, source_lon,
                        course_window=config.course_window,
                        course_min_m=config.course_min_m,
                        initial_yaw=config.initial_yaw)

    directory = run_directory(params.inspection_id, params.video_path)
    output_video = directory / f"{Path(params.video_path).stem}_annotated.mp4"
    detections_path = directory / "detections.jsonl"

    return run_annotation(params.video_path, track, params.tower_detections_path,
                          params.phase_detections_path, output_video, detections_path,
                          config, settings.MARKER_ICON, on_progress=activity.heartbeat)
