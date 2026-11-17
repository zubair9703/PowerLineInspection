"""Stage 2 as a workflow of its own: the circuit and phase model over one image or video.

Started as a child of InspectionWorkflow once the tower pass has written its boxes,
which this stage is keyed off.

On an image of the tower the OpenAI vision model can follow the model, when the request
asks for it: it is shown the image and, unless the backend leaves them out, the circuits
the model proposed, and returns the final circuits with their phase points. Those are
stored in their own table, and they are what the workflow hands on in place of the
model's.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from Activities import phase_activities as activities
    from Activities.dto import PHASE_WORKFLOW, CircuitPhasePersistParams, PhaseDetectionParams

SHORT = RetryPolicy(maximum_attempts=3)
DETECTION = RetryPolicy(maximum_attempts=2)


@workflow.defn(name=PHASE_WORKFLOW)
class PhaseDetectionWorkflow:
    @workflow.run
    async def run(self, params: PhaseDetectionParams) -> dict:
        phases = await workflow.execute_activity(
            activities.detect_phases, params,
            start_to_close_timeout=timedelta(hours=6),
            heartbeat_timeout=timedelta(minutes=2),
            retry_policy=DETECTION)
        if not params.openai_agent:
            return phases

        # Every attempt is billed by the vision model's provider, so two attempts only.
        # One model call may take minutes, and the activity heartbeats between calls.
        checked = await workflow.execute_activity(
            activities.check_circuit_phases, params,
            start_to_close_timeout=timedelta(hours=1),
            heartbeat_timeout=timedelta(minutes=12),
            retry_policy=DETECTION)

        info = workflow.info()
        await workflow.execute_activity(
            activities.persist_circuit_phases,
            CircuitPhasePersistParams(params.media_id, checked["result_path"],
                                      info.workflow_id, info.run_id),
            start_to_close_timeout=timedelta(minutes=5), retry_policy=SHORT)

        # The vision model's circuits are the final ones, so they are what is handed on.
        return phases | {"detections_path": checked["detections_path"],
                         "circuit_detections": checked["circuit_detections"]}
