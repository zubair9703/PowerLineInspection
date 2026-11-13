"""Persistence for per-frame detections."""

from sqlalchemy import delete, func, insert, select

from ..Models import FrameDetection

COLUMNS = ("frame_index", "tower_count", "circuit_count", "tower_boxes",
           "tower_confidences", "tower_ids", "circuit_boxes", "circuit_confidences",
           "circuit_ids", "phase_keypoints", "circuit_assignments")


class FrameDetectionRepository:
    def __init__(self, session):
        self.session = session

    def bulk_insert(self, media_id, inspection_id, records):
        """Insert one row per frame in a single executemany.

        Every row is given the same key set, and only the detection columns: the merged
        records also carry the frame's telemetry, which is stored in a table of its own.
        """
        rows = [{c: record.get(c) for c in COLUMNS}
                | {"media_id": media_id, "inspection_id": inspection_id}
                for record in records]
        if not rows:
            return 0
        self.session.execute(insert(FrameDetection), rows)
        return len(rows)

    def delete_for_media(self, media_id):
        """Clear a run's frames so a retried persist starts from a clean slate."""
        result = self.session.execute(
            delete(FrameDetection).where(FrameDetection.media_id == media_id))
        return result.rowcount

    def list_for_media(self, media_id, limit=200, offset=0):
        stmt = (select(FrameDetection)
                .where(FrameDetection.media_id == media_id)
                .order_by(FrameDetection.frame_index)
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def count_for_media(self, media_id):
        stmt = (select(func.count())
                .select_from(FrameDetection)
                .where(FrameDetection.media_id == media_id))
        return self.session.scalar(stmt)
