"""Stage 1 as a workflow of its own: the tower model over one image or video.

Started as a child of InspectionWorkflow, so the tower pass has its own history,
timeouts and retries and can be run or replayed on its own.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from Activities import tower_activities as activities
    from Activities.dto import TOWER_WORKFLOW, TowerDetectionParams

# Retrying a full clip is expensive, so two attempts only -- but the heartbeat timeout
# means a dead worker is retried in minutes rather than at the six-hour limit.
DETECTION = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=TOWER_WORKFLOW)
class TowerDetectionWorkflow:
    @workflow.run
    async def run(self, params: TowerDetectionParams) -> dict:
        return await workflow.execute_activity(
            activities.detect_towers, params,
            start_to_close_timeout=timedelta(hours=6),
            heartbeat_timeout=timedelta(minutes=2),
            retry_policy=DETECTION)
