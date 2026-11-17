"""Orchestration for the tower and phase run of one media file.

Started by the dataset workflow for each video and each image of the tower. The workflow
only sequences its steps and decides how failures are handled. No file, database or
model access happens here, so replay stays deterministic. Each model runs as a child
workflow of its own; this one prepares their inputs and combines their results.

The media is an image or a video. Both go through the two models and the merge. Telemetry
is extracted from the media itself, or from the telemetry file beside it when the media
carries none. Only a video is annotated: the annotation activity is not run for an image.
An image of the tower also has its earth peaks located, as a third child workflow after
the phases, when the request asks for it. When the request asks for the vision model's
check of the circuits and phases, the phase workflow runs it after its model, and what
follows uses the circuits the vision model returned.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ChildWorkflowError

from .earth_peak_workflow import EarthPeakDetectionWorkflow
from .phase_workflow import PhaseDetectionWorkflow
from .tower_workflow import TowerDetectionWorkflow

with workflow.unsafe.imports_passed_through():
    from Activities import annotation_activities, inspection_activities as activities
    from Activities.dto import (INSPECTION_WORKFLOW, AnnotationParams, EarthPeakParams,
                                MediaRequest,
                                MediaResult, MergeParams, PersistParams,
                                PhaseDetectionParams, RunStarted, TelemetryParams,
                                TowerDetectionParams)
    from Inspection.config import MEDIA_VIDEO

SHORT = RetryPolicy(maximum_attempts=3)

# Annotation decodes the whole clip again, so it gets the detection passes' timeouts.
ANNOTATION = RetryPolicy(maximum_attempts=2)


def failure_message(error):
    """What actually went wrong, for the run's error column.

    A child workflow's failure wraps its activity's failure, which wraps what the
    activity raised; those wrappers only say that something failed.
    """
    while isinstance(error, (ActivityError, ChildWorkflowError)) and error.cause is not None:
        error = error.cause
    return str(error)


@workflow.defn(name=INSPECTION_WORKFLOW)
class InspectionWorkflow:
    @workflow.run
    async def run(self, request: MediaRequest) -> MediaResult:
        info = workflow.info()
        is_video = request.media_type == MEDIA_VIDEO
        try:
            await workflow.execute_activity(
                activities.mark_running,
                RunStarted(request.media_id, info.workflow_id, info.run_id),
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)

            properties = await workflow.execute_activity(
                activities.probe_media,
                args=[request.media_id, request.media_path, request.media_type],
                start_to_close_timeout=timedelta(minutes=2), retry_policy=SHORT)

            # Telemetry comes from the media itself, or from the telemetry file beside it
            # when the media carries none.
            telemetry = await workflow.execute_activity(
                activities.extract_telemetry,
                TelemetryParams(request.media_id, request.media_path,
                                request.media_type, properties["width"],
                                properties["height"], properties["fps"],
                                request.telemetry_path),
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)

            towers = await workflow.execute_child_workflow(
                TowerDetectionWorkflow.run,
                TowerDetectionParams(request.media_id, request.media_path,
                                     request.media_type, request.max_frames),
                id=f"{info.workflow_id}-towers")

            # Stage 2 is keyed off the stage-1 boxes, so it waits for them.
            phases = await workflow.execute_child_workflow(
                PhaseDetectionWorkflow.run,
                PhaseDetectionParams(request.media_id, request.media_path,
                                     request.media_type, towers["detections_path"],
                                     request.max_frames, request.circuit_phase_agent),
                id=f"{info.workflow_id}-phases")

            # The earth peaks of the tower, on its image, once its phases are known.
            if request.detect_earth_peaks:
                await workflow.execute_child_workflow(
                    EarthPeakDetectionWorkflow.run,
                    EarthPeakParams(request.media_id, request.media_path,
                                    towers["detections_path"], telemetry["telemetry_path"]),
                    id=f"{info.workflow_id}-earth-peaks")

            merged = await workflow.execute_activity(
                activities.merge_detections,
                MergeParams(request.media_id, request.media_path,
                            towers["detections_path"], phases["detections_path"],
                            telemetry["telemetry_path"]),
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)

            # Only a video is annotated.
            output_path = None
            if is_video:
                annotation = await workflow.execute_activity(
                    annotation_activities.annotate_video,
                    AnnotationParams(request.media_id, request.media_path,
                                     merged["detections_path"], request.max_frames),
                    start_to_close_timeout=timedelta(hours=6),
                    heartbeat_timeout=timedelta(minutes=2),
                    retry_policy=ANNOTATION)
                output_path = annotation["output_path"]

            summary = {
                "frames_processed": merged["frames_processed"],
                "frames_with_tower": towers["frames_with_tower"],
                "tower_detections": towers["tower_detections"],
                "circuit_detections": phases["circuit_detections"],
                "output_path": output_path,
                "device": towers["device"],
            }
            persisted = await workflow.execute_activity(
                activities.persist_results,
                PersistParams(request.media_id, request.media_type,
                              merged["detections_path"], telemetry["summary"], summary),
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)
        except (ActivityError, ChildWorkflowError) as exc:
            await workflow.execute_activity(
                activities.mark_failed,
                args=[request.media_id, failure_message(exc)],
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)
            raise

        return MediaResult(
            media_id=request.media_id,
            output_path=output_path,
            frames_processed=merged["frames_processed"],
            frames_persisted=persisted)
