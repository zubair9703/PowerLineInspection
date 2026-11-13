"""Persistence for the flight-track summary of video runs."""

from sqlalchemy import delete, select

from ..Models import VideoTelemetrySummary


class VideoTelemetrySummaryRepository:
    def __init__(self, session):
        self.session = session

    def replace(self, media_id, values):
        """Store a media file's track summary, in place of any it already has.

        `values` carries the inspection ID the media file belongs to.

        A retried telemetry extraction therefore starts from a clean slate instead of
        colliding with the row its previous attempt wrote.
        """
        self.session.execute(delete(VideoTelemetrySummary).where(
            VideoTelemetrySummary.media_id == media_id))
        summary = VideoTelemetrySummary(media_id=media_id, **values)
        self.session.add(summary)
        self.session.flush()
        return summary

    def get_for_media(self, media_id):
        stmt = select(VideoTelemetrySummary).where(
            VideoTelemetrySummary.media_id == media_id)
        return self.session.scalars(stmt).first()
