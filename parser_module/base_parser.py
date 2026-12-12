"""
Base parser class — all parsers inherit from this.

Handles:
    - Writing news to SQLite (deduplication by ID)
    - Computing and caching embeddings
    - Structured logging
    - Retry logic for external calls
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from config import settings
from db.database import get_session
from db.models import News

logger = logging.getLogger(__name__)


def generate_news_id(text: str) -> str:
    """Deterministic UUID5 from news text."""
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, text))


class BaseParser:
    """Base class for all news parsers."""

    source_name: str = "unknown"

    def __init__(self, embedder=None):
        self.embedder = embedder
        logger.info(f"[{self.source_name}] Parser initialized")

    def _compute_embedding(self, text: str) -> Optional[bytes]:
        """Compute embedding and return as bytes for BLOB storage."""
        if self.embedder is None or not text:
            return None
        import numpy as np

        vec = self.embedder.encode(text)
        return np.array(vec, dtype=np.float32).tobytes()

    def save_news(
        self,
        news_id: str,
        text: str,
        full_text: Optional[str] = None,
        link: Optional[str] = None,
        source: Optional[str] = None,
        published_at: Optional[str] = None,
        views: Optional[int] = None,
    ) -> bool:
        """
        Save a news article to SQLite. Returns True if new, False if duplicate.
        Handles deduplication via primary key conflict.
        """
        source = source or self.source_name

        session: Session = get_session()
        try:
            # Check for duplicate
            existing = session.get(News, news_id)
            if existing is not None:
                logger.debug(f"[{source}] Duplicate, skipping: {text[:60]}")
                return False

            embedding = self._compute_embedding(text)

            news = News(
                id=news_id,
                text=text,
                full_text=full_text,
                link=link,
                source=source,
                views=views,
                published_at=published_at,
                collected_at=datetime.now(timezone.utc),
                processed=False,
                embedding=embedding,
            )
            session.add(news)
            session.commit()
            logger.info(f"[{source}] Saved: {text[:60]}...")
            return True
        except Exception as e:
            session.rollback()
            logger.error(f"[{source}] Error saving news: {e}")
            return False
        finally:
            session.close()

    def news_exists(self, news_id: str) -> bool:
        """Check if a news article already exists in the DB."""
        session = get_session()
        try:
            return session.get(News, news_id) is not None
        finally:
            session.close()
