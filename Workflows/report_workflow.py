"""The inspection report as a workflow of its own: the last one of an inspection.

Started as a child of InspectionDatasetWorkflow once the inspection document has been
written and nothing has failed. It makes the client's report, a PDF, from that document,
and records where the report is on the inspection's row.
"""

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from Activities import report_activities as activities
    from Activities.dto import REPORT_WORKFLOW

SHORT = RetryPolicy(maximum_attempts=3)


@workflow.defn(name=REPORT_WORKFLOW)
class InspectionReportWorkflow:
    @workflow.run
    async def run(self, inspection_id: str) -> dict:
        return await workflow.execute_activity(
            activities.create_report, inspection_id,
            start_to_close_timeout=timedelta(minutes=30), retry_policy=SHORT)
