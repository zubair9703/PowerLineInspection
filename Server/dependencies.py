"""API dependencies: a database session per request, and a shared Temporal client."""

from temporalio.client import Client

import settings
from Database.session import SessionLocal

_client = None


def get_session():
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


async def get_temporal_client():
    """One client for the process; connecting per request would be wasteful."""
    global _client
    if _client is None:
        _client = await Client.connect(settings.TEMPORAL_ADDRESS,
                                       namespace=settings.TEMPORAL_NAMESPACE)
    return _client
