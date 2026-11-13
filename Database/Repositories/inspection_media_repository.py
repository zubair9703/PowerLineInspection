"""Persistence for the media files of an inspection and their runs."""

from sqlalchemy import select

from ..Models import InspectionMedia


class InspectionMediaRepository:
    def __init__(self, session):
        self.session = session

    def create(self, inspection_id, values):
        media = InspectionMedia(inspection_id=inspection_id, **values)
        self.session.add(media)
        self.session.flush()
        return media

    def get(self, media_id):
        return self.session.get(InspectionMedia, media_id)

    def get_by_path(self, inspection_id, media_path):
        stmt = select(InspectionMedia).where(InspectionMedia.inspection_id == inspection_id,
                                             InspectionMedia.media_path == media_path)
        return self.session.scalars(stmt).first()

    def list(self, limit=50, offset=0):
        stmt = (select(InspectionMedia)
                .order_by(InspectionMedia.id.desc())
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def update(self, media, values):
        """Apply a dict of column values to a loaded media row."""
        for field, value in values.items():
            setattr(media, field, value)
        self.session.flush()
        return media
