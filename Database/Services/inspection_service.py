"""Business operations on inspections and the media rows they own."""

from datetime import datetime, timezone

from ..Models import (STATUS_COMPLETED, STATUS_FAILED, STATUS_NOT_PROCESSED, STATUS_PENDING,
                      STATUS_RUNNING)
from ..Repositories import InspectionMediaRepository, InspectionRepository


class DuplicateInspection(Exception):
    """The inspection ID is already taken by an inspection that did not fail."""


class InspectionService:
    def __init__(self, session):
        self.session = session
        self.inspections = InspectionRepository(session)
        self.media = InspectionMediaRepository(session)

    def get_inspection(self, inspection_id):
        return self.inspections.get(inspection_id)

    def list_inspections(self, limit=50, offset=0):
        return self.inspections.list(limit, offset)

    def _require(self, inspection_id):
        inspection = self.inspections.get(inspection_id)
        if inspection is None:
            raise LookupError(f"inspection {inspection_id} does not exist")
        return inspection

    def start_inspection(self, inspection_id, source_path, from_to=None):
        """Open the inspection of a dataset.

        `from_to` is the stretch of line the tower stands on, when the request gave one.

        An ID that is already in use is never overwritten. The one exception is an
        inspection that failed: it is reopened, so a dataset can be corrected and sent
        again, and the media that had already completed are kept. It keeps the `from_to`
        it had unless it is sent again with another.
        """
        existing = self.inspections.get(inspection_id)
        if existing is None:
            return self.inspections.create(inspection_id, source_path, from_to)
        if existing.status != STATUS_FAILED:
            raise DuplicateInspection(f"inspection {inspection_id} already exists with status "
                                      f"{existing.status}; it is not started again")
        return self.inspections.update(existing, {
            "source_path": source_path,
            "from_to": from_to or existing.from_to,
            "status": STATUS_PENDING,
            "error": None,
            "completed_at": None,
        })

    def attach_workflow(self, inspection_id, workflow_id):
        """Record which workflow was started for this inspection."""
        return self.inspections.update(self._require(inspection_id),
                                       {"workflow_id": workflow_id})

    def register_media(self, inspection_id, local_path, media):
        """Give every media file of the ingested dataset its row, and mark it running.

        `media` is what `list_media` returned for the local copy. A file that already has
        a row, from an earlier attempt, keeps it. A file routed to no model is recorded
        as not processed, unless an earlier attempt completed it. Returns the rows in the
        order of `media`.
        """
        self.inspections.update(self._require(inspection_id),
                                {"status": STATUS_RUNNING, "local_path": local_path})
        rows = []
        for item in media:
            row = self.media.get_by_path(inspection_id, item["media_path"])
            if row is None:
                row = self.media.create(inspection_id, {
                    "media_path": item["media_path"],
                    "media_type": item["media_type"],
                    "category": item["category"],
                    "spectrum": item["spectrum"],
                    "status": STATUS_PENDING if item["route"] else STATUS_NOT_PROCESSED,
                })
            elif item["route"] is None and row.status != STATUS_COMPLETED:
                self.media.update(row, {"status": STATUS_NOT_PROCESSED, "error": None})
            rows.append(row)
        return rows

    def save_result(self, inspection_id, result_path):
        """Record where the inspection's final document was written."""
        return self.inspections.update(self._require(inspection_id),
                                       {"result_path": result_path})

    def save_report(self, inspection_id, report_path):
        """Record where the inspection's report for the client was written."""
        return self.inspections.update(self._require(inspection_id),
                                       {"report_path": report_path})

    def finish_inspection(self, inspection_id, error=None):
        """Close the inspection: completed, or failed with what went wrong."""
        return self.inspections.update(self._require(inspection_id), {
            "status": STATUS_FAILED if error else STATUS_COMPLETED,
            "error": error,
            "completed_at": datetime.now(timezone.utc),
        })
