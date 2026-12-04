from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


settings = get_settings()

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    class_=Session,
)


def init_db() -> None:
    """Create database tables if they do not exist."""
    import app.db.models  # noqa: F401 - register ORM models with Base.metadata

    Base.metadata.create_all(bind=engine)


def check_db_connection() -> bool:
    """Verify PostgreSQL connectivity with a lightweight query."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
