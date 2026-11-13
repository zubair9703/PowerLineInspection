"""Persistence for the per-frame telemetry of videos."""

from sqlalchemy import delete, func, insert, select

from ..Models import VideoTelemetry


class VideoTelemetryRepository:
    def __init__(self, session):
        self.session = session

    def bulk_insert(self, media_id, inspection_id, rows):
        """Insert one row per frame in a single executemany."""
        if not rows:
            return 0
        self.session.execute(insert(VideoTelemetry),
                             [row | {"media_id": media_id, "inspection_id": inspection_id}
                              for row in rows])
        return len(rows)

    def delete_for_media(self, media_id):
        """Clear a run's telemetry so a retried persist starts from a clean slate."""
        result = self.session.execute(
            delete(VideoTelemetry).where(VideoTelemetry.media_id == media_id))
        return result.rowcount

    def list_for_media(self, media_id, limit=200, offset=0):
        stmt = (select(VideoTelemetry)
                .where(VideoTelemetry.media_id == media_id)
                .order_by(VideoTelemetry.frame_index)
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def count_for_media(self, media_id):
        stmt = (select(func.count())
                .select_from(VideoTelemetry)
                .where(VideoTelemetry.media_id == media_id))
        return self.session.scalar(stmt)
