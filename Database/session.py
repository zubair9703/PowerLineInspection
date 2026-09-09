"""Engine and session factory for the application database."""

from contextlib import contextmanager
from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import settings


def database_url():
    """The SQLAlchemy URL, assembled from parts.

    Built with quote_plus rather than formatted directly: the password contains an "@",
    which silently breaks a hand-written URL by looking like the host separator.
    """
    return (f"postgresql+psycopg://{quote_plus(settings.POSTGRES_USER)}"
            f":{quote_plus(settings.POSTGRES_PASSWORD)}"
            f"@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}")


engine = create_engine(database_url(), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope():
    """A session that commits on success and rolls back on any exception."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
