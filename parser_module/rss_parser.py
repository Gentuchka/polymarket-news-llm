"""
RSS news parser — writes directly to SQLite.

Monitors RSS feeds (Coindesk, Google News, etc.) and saves new articles.
"""

import logging
import time
from datetime import datetime, timedelta, timezone

import feedparser
from bs4 import BeautifulSoup
from dateutil.parser import parse as dateparse

from config import settings
from parser_module.base_parser import BaseParser, generate_news_id

logger = logging.getLogger(__name__)


def clean_html(text: str) -> str:
    """Strip HTML tags and return plain text."""
    return BeautifulSoup(text, "html.parser").get_text(separator=" ", strip=True)


class RSSParser(BaseParser):
    source_name = "rss"

    def __init__(self, feeds: list[tuple[str, str]], embedder=None):
        """
        Args:
            feeds: list of (url, source_name) tuples
            embedder: optional SentenceTransformer for computing embeddings
        """
        super().__init__(embedder=embedder)
        self.feeds = feeds
        self.freshness_minutes = settings.parser.rss_freshness_minutes

    def _is_fresh(self, published_iso: str) -> bool:
        """Check if article is within freshness window."""
        try:
            pub_time = dateparse(published_iso)
            if pub_time.tzinfo is None:
                pub_time = pub_time.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            return (now - pub_time) < timedelta(minutes=self.freshness_minutes)
        except Exception as e:
            logger.warning(f"Failed to parse date '{published_iso}': {e}")
            return True  # Accept if we can't parse — let downstream decide

    def _extract_entries(self, feed, source_name: str) -> list[dict]:
        """Parse feedparser object into list of news dicts."""
        entries = []
        for entry in feed.entries:
            raw_title = getattr(entry, "title", "") or ""
            title = clean_html(raw_title)

            if hasattr(entry, "content") and entry.content:
                raw_text = entry.content[0].value
            elif hasattr(entry, "summary"):
                raw_text = entry.summary
            else:
                raw_text = ""

            body = clean_html(raw_text)
            news_id = generate_news_id(title)
            published = getattr(entry, "published", "") or ""
            link = getattr(entry, "link", "") or ""

            try:
                published_iso = dateparse(published).isoformat() if published else ""
            except Exception:
                published_iso = published

            entries.append(
                {
                    "news_id": news_id,
                    "text": title,
                    "full_text": f"{title}. {body}".strip(),
                    "link": link,
                    "date": published_iso,
                    "source": source_name,
                }
            )
        return entries

    def poll_once(self) -> int:
        """Poll all feeds once. Returns count of new articles saved."""
        new_count = 0
        for feed_url, source_name in self.feeds:
            try:
                feed = feedparser.parse(feed_url)
            except Exception as e:
                logger.error(f"[{source_name}] Failed to fetch feed: {e}")
                continue

            entries = self._extract_entries(feed, source_name)

            for entry in entries:
                if not self._is_fresh(entry["date"]):
                    continue

                saved = self.save_news(
                    news_id=entry["news_id"],
                    text=entry["text"],
                    full_text=entry["full_text"],
                    link=entry["link"],
                    source=entry["source"],
                    published_at=entry["date"],
                )
                if saved:
                    new_count += 1

        return new_count

    def run(self):
        """Continuous monitoring loop."""
        logger.info(f"RSS parser started, polling every {settings.parser.timeout}s")
        while True:
            try:
                new_count = self.poll_once()
                logger.info(f"RSS poll complete: {new_count} new articles")
            except Exception as e:
                logger.error(f"RSS poll error: {e}")
            time.sleep(settings.parser.timeout)
