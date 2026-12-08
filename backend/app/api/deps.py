"""API dependencies for IncidentForce."""

from __future__ import annotations

from typing import Annotated, AsyncGenerator

from fastapi import Depends
from sqlalchemy.orm import Session

from ..database import SessionLocal


async def get_db_session() -> AsyncGenerator[Session, None]:
    """Yield a SQLAlchemy session for dependency injection.

    Using an async generator avoids FastAPI running the sync dependency
    in a thread pool (which can cause issues with SQLite thread binding).
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Re-export for convenience
GetDB = Annotated[Session, Depends(get_db_session)]
