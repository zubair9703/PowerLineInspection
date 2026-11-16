"""The inspection report activity: the client's PDF, from the inspection document.

The report itself is the work of `Inspection.Inspection_Report`; the inspection's row is
that of the database service.
"""

import json
from pathlib import Path

from temporalio import activity
from temporalio.exceptions import ApplicationError

import settings
from Database.Services import InspectionService
from Database.session import session_scope
from Inspection.Input_Ingestion.dataset import IMAGE, RGB, TOWER_IMAGE, path_in_source
from Inspection.Inspection_Report.report import create_report as create


@activity.defn
def create_report(inspection_id: str) -> dict:
    """Make the inspection's report for the client and record where it is.

    Reads the inspection document that `assign_images` wrote. The report is written
    beside it, as `output/<inspection id>/<tower id>_inspection_report.pdf`, so that it
    is uploaded with the document; its pages and pictures are built under
    `runs/<inspection id>/report/`.

    The document names an image by its S3 path or its file name; the report opens the
    local copy of the same file. The report covers the circuit phases and the earth
    peaks, not the tower body or the unassigned images.

    A report that cannot be made as things are fails without being retried: severity
    files that are wrong, a photo without a file, or no Chrome to print the pages with.
    """
    with session_scope() as session:
        inspection = InspectionService(session).get_inspection(inspection_id)
        document_path = Path(inspection.result_path)
        photos = {path_in_source(media.media_path, inspection.local_path,
                                 inspection.source_path): media.media_path
                  for media in inspection.media
                  if media.spectrum == RGB and media.category in (TOWER_IMAGE, IMAGE)}

    document = json.loads(document_path.read_text())
    report_path = document_path.with_name(
        f"{document['tower']['tower_id']}_inspection_report.pdf")
    try:
        report = create(document, photos, settings.REPORT_DIR,
                        settings.RUNS_DIR / inspection_id / "report", report_path,
                        settings.CHROME_PATH)
    except (ValueError, FileNotFoundError) as exc:
        raise ApplicationError(str(exc), non_retryable=True) from exc

    with session_scope() as session:
        InspectionService(session).save_report(inspection_id, str(report_path))
    return {"report_path": str(report_path), **report}
