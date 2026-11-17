"""Persistence for the circuits and phase points the vision model gave for an image."""

from sqlalchemy import delete, select

from ..Models import CircuitPhaseDetection


class CircuitPhaseDetectionRepository:
    def __init__(self, session):
        self.session = session

    def replace(self, media_id, values):
        """Store a media file's circuit and phase detection, in place of any it has.

        `values` carries the inspection ID the media file belongs to. A retried persist
        therefore starts from a clean slate instead of colliding with an earlier row.
        """
        self.session.execute(
            delete(CircuitPhaseDetection).where(CircuitPhaseDetection.media_id == media_id))
        detection = CircuitPhaseDetection(media_id=media_id, **values)
        self.session.add(detection)
        self.session.flush()
        return detection

    def get_for_media(self, media_id):
        stmt = select(CircuitPhaseDetection).where(CircuitPhaseDetection.media_id == media_id)
        return self.session.scalars(stmt).first()
