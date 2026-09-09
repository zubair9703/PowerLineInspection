"""Orchestration for one inspection run.

The workflow only sequences its steps and decides how failures are handled. No file,
database or model access happens here, so replay stays deterministic. Each model runs as
a child workflow of its own; this one prepares their inputs and combines their results.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ChildWorkflowError

from .phase_workflow import PhaseDetectionWorkflow
from .tower_workflow import TowerDetectionWorkflow

with workflow.unsafe.imports_passed_through():
    from Activities import annotation_activities, inspection_activities as activities
    from Activities.dto import (INSPECTION_WORKFLOW, AnnotationParams, InspectionRequest,
                                InspectionResult, PersistParams, PhaseDetectionParams,
                                RunStarted, TelemetryParams, TowerDetectionParams)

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
    async def run(self, request: InspectionRequest) -> InspectionResult:
        info = workflow.info()
        device = request.device or "auto"
        try:
            await workflow.execute_activity(
                activities.mark_running,
                RunStarted(request.inspection_id, info.workflow_id, info.run_id, device),
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)

            properties = await workflow.execute_activity(
                activities.probe_video,
                args=[request.inspection_id, request.video_path],
                start_to_close_timeout=timedelta(minutes=2), retry_policy=SHORT)

            telemetry = await workflow.execute_activity(
                activities.extract_telemetry,
                TelemetryParams(request.inspection_id, request.video_path,
                                request.source_geojson_path, properties["fps"]),
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)

            towers = await workflow.execute_child_workflow(
                TowerDetectionWorkflow.run,
                TowerDetectionParams(request.inspection_id, request.video_path, device,
                                     request.max_frames),
                id=f"{info.workflow_id}-towers")

            # Stage 2 is keyed off the stage-1 boxes, so it waits for them.
            phases = await workflow.execute_child_workflow(
                PhaseDetectionWorkflow.run,
                PhaseDetectionParams(request.inspection_id, request.video_path,
                                     towers["detections_path"], device, request.max_frames),
                id=f"{info.workflow_id}-phases")

            annotation = await workflow.execute_activity(
                annotation_activities.annotate_video,
                AnnotationParams(request.inspection_id, request.video_path,
                                 request.source_geojson_path, telemetry["track_path"],
                                 towers["detections_path"], phases["detections_path"],
                                 properties["fps"], request.max_frames),
                start_to_close_timeout=timedelta(hours=6),
                heartbeat_timeout=timedelta(minutes=2),
                retry_policy=ANNOTATION)

            summary = {
                "frames_processed": annotation["frames_processed"],
                "frames_with_tower": towers["frames_with_tower"],
                "tower_detections": towers["tower_detections"],
                "circuit_detections": phases["circuit_detections"],
                "output_video_path": annotation["output_video_path"],
                "device": towers["device"],
            }
            persisted = await workflow.execute_activity(
                activities.persist_results,
                PersistParams(request.inspection_id, annotation["detections_path"],
                              telemetry["summary"], summary),
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)
        except (ActivityError, ChildWorkflowError) as exc:
            await workflow.execute_activity(
                activities.mark_failed,
                args=[request.inspection_id, failure_message(exc)],
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)
            raise

        return InspectionResult(
            inspection_id=request.inspection_id,
            output_video_path=annotation["output_video_path"],
            frames_processed=annotation["frames_processed"],
            frames_persisted=persisted)
