"""Earth-peak detection as a workflow of its own, on one image of the tower.

Started as a child of InspectionWorkflow after the tower and phase models have run on the
image, when the backend has earth-peak detection enabled. The vision model locates the
peaks, each peak is then given its side of the tower, and the result is stored in its
table together with this workflow's id and run id.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from Activities import earth_peak_activities as activities
    from Activities.dto import EARTH_PEAK_WORKFLOW, EarthPeakParams, EarthPeakPersistParams

SHORT = RetryPolicy(maximum_attempts=3)

# Every attempt is billed by the vision model's provider, so two attempts only.
DETECTION = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=EARTH_PEAK_WORKFLOW)
class EarthPeakDetectionWorkflow:
    @workflow.run
    async def run(self, params: EarthPeakParams) -> dict:
        info = workflow.info()
        await workflow.execute_activity(
            activities.detect_earth_peaks, params,
            start_to_close_timeout=timedelta(minutes=15), retry_policy=DETECTION)

        directions = await workflow.execute_activity(
            activities.assign_earth_peak_directions, params,
            start_to_close_timeout=timedelta(minutes=2), retry_policy=SHORT)

        await workflow.execute_activity(
            activities.persist_earth_peaks,
            EarthPeakPersistParams(params.media_id, directions["earth_peaks_path"],
                                   info.workflow_id, info.run_id),
            start_to_close_timeout=timedelta(minutes=5), retry_policy=SHORT)
        return directions
