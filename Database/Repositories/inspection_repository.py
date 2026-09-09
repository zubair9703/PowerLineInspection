"""Persistence for inspection runs."""

from sqlalchemy import select

from ..Models import Inspection


class InspectionRepository:
    def __init__(self, session):
        self.session = session

    def create(self, video_path, source_geojson_path, workflow_id=None, status=None):
        inspection = Inspection(video_path=video_path,
                                source_geojson_path=source_geojson_path,
                                workflow_id=workflow_id)
        if status:
            inspection.status = status
        self.session.add(inspection)
        self.session.flush()
        return inspection

    def get(self, inspection_id):
        return self.session.get(Inspection, inspection_id)

    def list(self, limit=50, offset=0):
        stmt = (select(Inspection)
                .order_by(Inspection.id.desc())
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def update(self, inspection, values):
        """Apply a dict of column values to a loaded inspection."""
        for field, value in values.items():
            setattr(inspection, field, value)
        self.session.flush()
        return inspection
