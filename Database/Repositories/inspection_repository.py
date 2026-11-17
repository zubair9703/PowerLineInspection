"""Persistence for inspections."""

from sqlalchemy import select

from ..Models import Inspection


class InspectionRepository:
    def __init__(self, session):
        self.session = session

    def create(self, inspection_id, source_path, from_to=None):
        inspection = Inspection(inspection_id=inspection_id, source_path=source_path,
                                from_to=from_to)
        self.session.add(inspection)
        self.session.flush()
        return inspection

    def get(self, inspection_id):
        return self.session.get(Inspection, inspection_id)

    def list(self, limit=50, offset=0):
        stmt = (select(Inspection)
                .order_by(Inspection.created_at.desc())
                .limit(limit).offset(offset))
        return list(self.session.scalars(stmt))

    def update(self, inspection, values):
        """Apply a dict of column values to a loaded inspection."""
        for field, value in values.items():
            setattr(inspection, field, value)
        self.session.flush()
        return inspection
