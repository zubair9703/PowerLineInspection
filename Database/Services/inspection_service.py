"""Business operations on inspection runs.

Routes and Temporal activities call this layer only; it owns the ordering of repository
calls and the meaning of each status transition.
"""

from datetime import datetime, timezone

from ..Models import STATUS_COMPLETED, STATUS_FAILED, STATUS_RUNNING
from ..Repositories import FrameDetectionRepository, InspectionRepository


class InspectionService:
    def __init__(self, session):
        self.session = session
        self.inspections = InspectionRepository(session)
        self.frames = FrameDetectionRepository(session)

    def create_inspection(self, video_path, source_geojson_path, workflow_id=None):
        return self.inspections.create(video_path, source_geojson_path, workflow_id)

    def attach_workflow(self, inspection_id, workflow_id):
        """Record which workflow was started for this run."""
        return self.inspections.update(self._require(inspection_id),
                                       {"workflow_id": workflow_id})

    def get_inspection(self, inspection_id):
        return self.inspections.get(inspection_id)

    def list_inspections(self, limit=50, offset=0):
        return self.inspections.list(limit, offset)

    def get_frames(self, inspection_id, limit=200, offset=0):
        return self.frames.list_for_inspection(inspection_id, limit, offset)

    def count_frames(self, inspection_id):
        return self.frames.count_for_inspection(inspection_id)

    def _require(self, inspection_id):
        inspection = self.inspections.get(inspection_id)
        if inspection is None:
            raise LookupError(f"inspection {inspection_id} does not exist")
        return inspection

    def mark_running(self, inspection_id, workflow_id, run_id, device):
        return self.inspections.update(self._require(inspection_id), {
            "status": STATUS_RUNNING,
            "workflow_id": workflow_id,
            "run_id": run_id,
            "device": device,
            "error": None,
        })

    def save_video_properties(self, inspection_id, properties):
        return self.inspections.update(self._require(inspection_id), {
            "fps": properties["fps"],
            "width": properties["width"],
            "height": properties["height"],
            "frame_count": properties["frame_count"],
        })

    def save_telemetry_summary(self, inspection_id, summary):
        return self.inspections.update(self._require(inspection_id), dict(summary))

    def save_results(self, inspection_id, detection_summary, records):
        """Store the per-frame detections and the run totals, and complete the run.

        Frames are cleared first so a retried activity does not collide with the rows its
        previous attempt already wrote.
        """
        inspection = self._require(inspection_id)
        self.frames.delete_for_inspection(inspection_id)
        written = self.frames.bulk_insert(inspection_id, records)
        self.inspections.update(inspection, {
            "frames_processed": detection_summary["frames_processed"],
            "frames_with_tower": detection_summary["frames_with_tower"],
            "tower_detections": detection_summary["tower_detections"],
            "circuit_detections": detection_summary["circuit_detections"],
            "output_video_path": detection_summary["output_video_path"],
            "device": detection_summary.get("device"),
            "status": STATUS_COMPLETED,
            "completed_at": datetime.now(timezone.utc),
        })
        return written

    def mark_failed(self, inspection_id, error):
        return self.inspections.update(self._require(inspection_id), {
            "status": STATUS_FAILED,
            "error": error,
            "completed_at": datetime.now(timezone.utc),
        })
