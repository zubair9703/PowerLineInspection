"""Detection visualisation: the merged detections and the geo HUD drawn onto a video."""

from pathlib import Path

from temporalio import activity

from Inspection.Inferencing.pipeline import run_annotation
from Inspection.config import PipelineConfig

from .dto import AnnotationParams
from .paths import require_file, run_directory


@activity.defn
def annotate_video(params: AnnotationParams) -> dict:
    """Write the annotated video from the merged per-frame detections.

    Only a video is annotated; the workflow does not call this for an image.
    """
    require_file(params.video_path, "video not found")
    require_file(params.detections_path, "merged detections not found")

    config = PipelineConfig(max_frames=params.max_frames)
    directory = run_directory(params.media_id, params.video_path)
    output_video = directory / f"{Path(params.video_path).stem}_annotated.mp4"

    return run_annotation(params.video_path, params.detections_path, output_video, config,
                          on_progress=activity.heartbeat)
