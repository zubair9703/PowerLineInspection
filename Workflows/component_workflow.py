"""Orchestration for the component run of one zoomed image.

Started by the dataset workflow for each image of `image/RGB`, so every image has its own
history, timeouts and retries. The image's telemetry is extracted here, by an activity of
its own, because it is stored with the components found on the image.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

from .inspection_workflow import failure_message

with workflow.unsafe.imports_passed_through():
    from Activities import component_activities, inspection_activities
    from Activities.dto import (COMPONENT_WORKFLOW, ComponentDetectionParams,
                                ComponentPersistParams, RunStarted)
    from Inspection.config import MEDIA_IMAGE

SHORT = RetryPolicy(maximum_attempts=3)

# Every attempt is billed by the vision model's provider, so two attempts only. One model
# call may take minutes, and the activity heartbeats between calls.
DETECTION = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=COMPONENT_WORKFLOW)
class ComponentDetectionWorkflow:
    @workflow.run
    async def run(self, params: ComponentDetectionParams) -> dict:
        info = workflow.info()
        try:
            await workflow.execute_activity(
                inspection_activities.mark_running,
                RunStarted(params.media_id, info.workflow_id, info.run_id),
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)

            await workflow.execute_activity(
                inspection_activities.probe_media,
                args=[params.media_id, params.image_path, MEDIA_IMAGE],
                start_to_close_timeout=timedelta(minutes=2), retry_policy=SHORT)

            # The telemetry costs nothing, so it is read before the billed detection.
            telemetry = await workflow.execute_activity(
                component_activities.extract_image_telemetry, params,
                start_to_close_timeout=timedelta(minutes=2), retry_policy=SHORT)

            components = await workflow.execute_activity(
                component_activities.detect_components, params,
                start_to_close_timeout=timedelta(hours=1),
                heartbeat_timeout=timedelta(minutes=12),
                retry_policy=DETECTION)

            await workflow.execute_activity(
                component_activities.persist_components,
                ComponentPersistParams(params.media_id, components["components_path"],
                                       telemetry["telemetry_path"]),
                start_to_close_timeout=timedelta(minutes=5), retry_policy=SHORT)
        except ActivityError as exc:
            await workflow.execute_activity(
                inspection_activities.mark_failed,
                args=[params.media_id, failure_message(exc)],
                start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)
            raise

        return components | {"telemetry_path": telemetry["telemetry_path"]}
