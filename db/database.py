from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from config import settings
from db.models import Base


def _ensure_data_dir():
    """Create the data/ directory for SQLite if it doesn't exist."""
    db_url = settings.db.url
    if db_url.startswith("sqlite"):
        db_path = db_url.replace("sqlite:///", "")
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)


_ensure_data_dir()

engine = create_engine(
    settings.db.url,
    echo=settings.db.echo,
    # SQLite needs check_same_thread=False for multi-process usage
    connect_args={"check_same_thread": False}
    if settings.db.url.startswith("sqlite")
    else {},
)

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db():
    """Create all tables if they don't exist."""
    Base.metadata.create_all(engine)


def get_session() -> Session:
    """Get a new session. Caller is responsible for closing it."""
    return SessionLocal()
