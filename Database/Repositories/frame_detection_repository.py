"""Persistence for per-frame detections."""

from sqlalchemy import delete, func, insert, select

from ..Models import FrameDetection

COLUMNS = ("inspection_id", "frame_index", "camera_lat", "camera_lon", "camera_alt",
           "course_deg", "speed_ms", "course_solved", "source_distance_m",
           "source_bearing_deg", "source_relative_deg", "tower_count", "circuit_count",
           "tower_boxes", "circuit_boxes", "phase_keypoints")


class FrameDetectionRepository:
    def __init__(self, session):
        self.session = session

    def bulk_insert(self, inspection_id, records):
        """Insert one row per frame in a single executemany.

        Every row is given the same key set: a frame with no pose (the aircraft has not
        moved yet, so there is no course) would otherwise make SQLAlchemy fall back to
        one statement per distinct key set.
        """
        rows = [{c: record.get(c) for c in COLUMNS} | {"inspection_id": inspection_id}
                for record in records]
        if not rows:
            return 0
        self.session.execute(insert(FrameDetection), rows)
        return len(rows)

    def delete_for_inspection(self, inspection_id):
        """Clear a run's frames so a retried persist starts from a clean slate."""
        result = self.session.execute(
            delete(FrameDetection).where(FrameDetection.inspection_id == inspection_id))
        return result.rowcount

    def list_for_inspection(self, inspection_id, limit=200, offset=0):
        stmt = (select(FrameDetection)
                .where(FrameDetection.inspection_id == inspection_id)
                .order_by(FrameDetection.frame_index)
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def count_for_inspection(self, inspection_id):
        stmt = (select(func.count())
                .select_from(FrameDetection)
                .where(FrameDetection.inspection_id == inspection_id))
        return self.session.scalar(stmt)
