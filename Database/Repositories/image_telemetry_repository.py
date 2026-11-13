"""Persistence for the telemetry of still and zoomed images."""

from sqlalchemy import delete, select

from ..Models import ImageTelemetry


class ImageTelemetryRepository:
    def __init__(self, session):
        self.session = session

    def replace(self, media_id, values):
        """Store a media file's image telemetry, in place of any it already has.

        `values` carries the inspection ID the media file belongs to.

        A retried persist therefore starts from a clean slate instead of colliding with
        the row its previous attempt wrote.
        """
        self.session.execute(
            delete(ImageTelemetry).where(ImageTelemetry.media_id == media_id))
        telemetry = ImageTelemetry(media_id=media_id, **values)
        self.session.add(telemetry)
        self.session.flush()
        return telemetry

    def get_for_media(self, media_id):
        stmt = select(ImageTelemetry).where(ImageTelemetry.media_id == media_id)
        return self.session.scalars(stmt).first()
