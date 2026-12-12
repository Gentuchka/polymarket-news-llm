"""
Disclose.tv parser — writes directly to SQLite.

Parses the disclose.tv front page for news articles.
"""

import logging
import time
import uuid
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup

from config import settings
from parser_module.base_parser import BaseParser, generate_news_id

logger = logging.getLogger(__name__)


class DisclosetvParser(BaseParser):
    source_name = "disclosetv"

    URL = "https://www.disclose.tv"
    HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def __init__(self, embedder=None):
        super().__init__(embedder=embedder)

    def _fetch_articles(self) -> list[dict]:
        """Fetch and parse articles from disclose.tv."""
        try:
            resp = requests.get(self.URL, headers=self.HEADERS, timeout=10)
            resp.raise_for_status()
        except requests.RequestException as e:
            logger.error(f"Failed to fetch disclose.tv: {e}")
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        articles = []

        for article in soup.find_all("article", class_="article"):
            title_tag = article.find("h3", class_="title")
            if not title_tag or not title_tag.a:
                continue

            title = title_tag.a.text.strip()
            url = title_tag.a.get("href", "")

            # Category
            cat_tag = article.find("span", class_="kicker-text")
            category = cat_tag.text.strip() if cat_tag else ""

            articles.append(
                {
                    "title": title,
                    "url": url,
                    "category": category,
                }
            )

        return articles

    def poll_once(self) -> int:
        """Fetch articles and save new ones to DB."""
        articles = self._fetch_articles()
        new_count = 0

        for art in articles:
            news_id = generate_news_id(art["title"])
            saved = self.save_news(
                news_id=news_id,
                text=art["title"],
                full_text=f"[{art['category']}] {art['title']}" if art["category"] else art["title"],
                link=art["url"],
                source=self.source_name,
                published_at=datetime.now(timezone.utc).isoformat(),
            )
            if saved:
                new_count += 1

        return new_count

    def run(self):
        """Continuous monitoring loop."""
        logger.info(f"DiscloseTV parser started, polling every {settings.parser.timeout}s")
        while True:
            try:
                new_count = self.poll_once()
                logger.info(f"DiscloseTV poll complete: {new_count} new articles")
            except Exception as e:
                logger.error(f"DiscloseTV poll error: {e}")
            time.sleep(settings.parser.timeout)
