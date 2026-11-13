"""Stage 2 as a workflow of its own: the circuit and phase model over one image or video.

Started as a child of InspectionWorkflow once the tower pass has written its boxes,
which this stage is keyed off.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from Activities import phase_activities as activities
    from Activities.dto import PHASE_WORKFLOW, PhaseDetectionParams

DETECTION = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=PHASE_WORKFLOW)
class PhaseDetectionWorkflow:
    @workflow.run
    async def run(self, params: PhaseDetectionParams) -> dict:
        return await workflow.execute_activity(
            activities.detect_phases, params,
            start_to_close_timeout=timedelta(hours=6),
            heartbeat_timeout=timedelta(minutes=2),
            retry_policy=DETECTION)
