"""Persistence for earth-peak detections."""

from sqlalchemy import delete, select

from ..Models import EarthPeakDetection


class EarthPeakDetectionRepository:
    def __init__(self, session):
        self.session = session

    def replace(self, media_id, values):
        """Store a media file's earth-peak detection, in place of any it already has.

        `values` carries the inspection ID the media file belongs to. A retried persist
        therefore starts from a clean slate instead of colliding with an earlier row.
        """
        self.session.execute(
            delete(EarthPeakDetection).where(EarthPeakDetection.media_id == media_id))
        detection = EarthPeakDetection(media_id=media_id, **values)
        self.session.add(detection)
        self.session.flush()
        return detection

    def get_for_media(self, media_id):
        stmt = select(EarthPeakDetection).where(EarthPeakDetection.media_id == media_id)
        return self.session.scalars(stmt).first()
