from collections.abc import Generator

from sqlalchemy.orm import Session

from app.core.database import SessionLocal


def get_db() -> Generator[Session, None, None]:
    """
    Provides a database session for the duration
    of a request and closes it afterward.
    """
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()