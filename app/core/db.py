from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session as OrmSession
from sqlalchemy.pool import StaticPool
from typing import Generator
from contextlib import contextmanager

from app.core.settings import settings
from app.core.models import Base

DATABASE_URL = settings.database_url

if DATABASE_URL.startswith("sqlite") and (
    DATABASE_URL == "sqlite:///:memory:" or DATABASE_URL.endswith(":memory:")
):
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
else:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False}
        if DATABASE_URL.startswith("sqlite")
        else {},
        poolclass=StaticPool,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    """
    Initialize the database and create tables.
    """
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[OrmSession, None, None]:
    """
    yield a DB session and close it after request
    """

    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Generator[OrmSession, None, None]:
    """
    Context manager for manual DB session usage outside FastAPI dependency injection.
    """

    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            db.rollback()
        except Exception:
            pass
        db.close()
