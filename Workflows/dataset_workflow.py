"""Orchestration for one inspection dataset.

The dataset is brought to the local input directory and checked against the input
contract, then each of its media files is run as a child workflow of its own:

    Video/RGB, Tower_image/RGB  ->  InspectionWorkflow (tower and phase detection)
    image/RGB                   ->  ComponentDetectionWorkflow

Thermal media is recorded with the inspection and goes to no model. The files run one
after another, as there is a single accelerator to share. One file failing does not stop
the others; the inspection then ends as failed, naming the files that did.

Once the models have run, the zoomed images are assigned to the tower's phases, earth
peaks and body sides, and the inspection document is written. The last workflow,
InspectionReportWorkflow, then makes the client's report from that document. When every
step has succeeded, the document and the report are uploaded to the dataset's own folder
in S3, under `output/`, and the working files of every run under `run/`.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError, ApplicationError, ChildWorkflowError

from .component_workflow import ComponentDetectionWorkflow
from .inspection_workflow import InspectionWorkflow, failure_message
from .report_workflow import InspectionReportWorkflow

with workflow.unsafe.imports_passed_through():
    from Activities import dataset_activities as activities
    from Activities.dto import (DATASET_WORKFLOW, ComponentDetectionParams, DatasetRequest,
                                DatasetResult, MediaRequest)
    from Inspection.Input_Ingestion.dataset import TOWER_PHASE

SHORT = RetryPolicy(maximum_attempts=3)


@workflow.defn(name=DATASET_WORKFLOW)
class InspectionDatasetWorkflow:
    @workflow.run
    async def run(self, request: DatasetRequest) -> DatasetResult:
        info = workflow.info()
        try:
            local_path = await workflow.execute_activity(
                activities.prepare_dataset, request,
                start_to_close_timeout=timedelta(hours=1), retry_policy=SHORT)

            media = await workflow.execute_activity(
                activities.register_media, args=[request.inspection_id, local_path],
                start_to_close_timeout=timedelta(minutes=5), retry_policy=SHORT)
        except ActivityError as exc:
            await self.finish(request.inspection_id, failure_message(exc))
            raise

        failures = []
        for item in media["pending"]:
            child_id = f"{info.workflow_id}-{item['media_id']}"
            try:
                if item["route"] == TOWER_PHASE:
                    await workflow.execute_child_workflow(
                        InspectionWorkflow.run,
                        MediaRequest(item["media_id"], item["media_path"],
                                     item["media_type"], request.max_frames,
                                     item["telemetry_path"], item["detect_earth_peaks"],
                                     item["circuit_phase_agent"]),
                        id=child_id)
                else:
                    await workflow.execute_child_workflow(
                        ComponentDetectionWorkflow.run,
                        ComponentDetectionParams(item["media_id"], item["media_path"],
                                                 item["telemetry_path"]),
                        id=child_id)
            except ChildWorkflowError as exc:
                failures.append(f"{item['name']}: {failure_message(exc)}")

        # Every still to its place on the tower, from what the models stored.
        assignment = {"result_path": None}
        try:
            assignment = await workflow.execute_activity(
                activities.assign_images, request.inspection_id,
                start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)
        except ActivityError as exc:
            failures.append(f"image assignment: {failure_message(exc)}")

        # The client's report, from the finished document. Only a complete inspection gets
        # one: with a failure, the document would be a partial one.
        report = {"report_path": None}
        if assignment["result_path"] is not None and not failures:
            try:
                report = await workflow.execute_child_workflow(
                    InspectionReportWorkflow.run, request.inspection_id,
                    id=f"{info.workflow_id}-report")
            except ChildWorkflowError as exc:
                failures.append(f"inspection report: {failure_message(exc)}")

        # The document and the report go back to where the dataset came from.
        uploaded = []
        if assignment["result_path"] is not None and not failures:
            try:
                upload = await workflow.execute_activity(
                    activities.upload_output, request,
                    start_to_close_timeout=timedelta(minutes=15), retry_policy=SHORT)
                uploaded = upload["uploaded"]
            except ActivityError as exc:
                failures.append(f"upload of the output: {failure_message(exc)}")

        # So do the working files of the runs, into the dataset's run folder. A run with
        # annotated videos uploads hundreds of megabytes, hence the long timeout.
        run_files_uploaded = 0
        if not failures:
            try:
                runs = await workflow.execute_activity(
                    activities.upload_runs, request,
                    start_to_close_timeout=timedelta(hours=2), retry_policy=SHORT)
                run_files_uploaded = runs["uploaded"]
            except ActivityError as exc:
                failures.append(f"upload of the runs: {failure_message(exc)}")

        error = "; ".join(failures) or None
        await self.finish(request.inspection_id, error)
        if error:
            raise ApplicationError(error, non_retryable=True)

        return DatasetResult(
            inspection_id=request.inspection_id,
            local_path=local_path,
            media_total=media["media_total"],
            media_processed=len(media["pending"]),
            result_path=assignment["result_path"],
            report_path=report["report_path"],
            uploaded=uploaded,
            run_files_uploaded=run_files_uploaded)

    async def finish(self, inspection_id, error):
        await workflow.execute_activity(
            activities.finish_dataset, args=[inspection_id, error],
            start_to_close_timeout=timedelta(minutes=1), retry_policy=SHORT)
