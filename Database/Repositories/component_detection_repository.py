"""Persistence for component detections."""

from sqlalchemy import delete, select

from ..Models import ComponentDetection


class ComponentDetectionRepository:
    def __init__(self, session):
        self.session = session

    def replace(self, media_id, values):
        """Store a media file's component detection, in place of any it already has.

        `values` carries the inspection ID the media file belongs to.

        A retried persist therefore starts from a clean slate instead of colliding with
        the row its previous attempt wrote.
        """
        self.session.execute(
            delete(ComponentDetection).where(ComponentDetection.media_id == media_id))
        detection = ComponentDetection(media_id=media_id, **values)
        self.session.add(detection)
        self.session.flush()
        return detection

    def get_for_media(self, media_id):
        stmt = select(ComponentDetection).where(
            ComponentDetection.media_id == media_id)
        return self.session.scalars(stmt).first()
