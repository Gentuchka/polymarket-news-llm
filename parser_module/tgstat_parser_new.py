"""
TGStat parser — Selenium-based, writes directly to SQLite.

Monitors TGStat channel pages via undetected-chromedriver.
"""

import logging
import random
import time

from bs4 import BeautifulSoup
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from config import settings
from parser_module.base_parser import BaseParser

logger = logging.getLogger(__name__)


def extract_messages_from_html(html: str) -> list[dict]:
    """Parse TGStat HTML for post containers."""
    soup = BeautifulSoup(html, "lxml")
    messages = []

    for div in soup.find_all("div", class_="post-container"):
        post_id_attr = div.get("id")
        if not post_id_attr or not post_id_attr.startswith("post-"):
            continue

        news_id = post_id_attr.replace("post-", "").strip()
        post_text_div = div.find("div", class_="post-text")
        text = post_text_div.get_text(separator="\n", strip=True) if post_text_div else ""

        if text:
            messages.append({"news_id": news_id, "text": text})

    return messages


def init_driver(stealth_mode: bool = False):
    """Initialize undetected-chromedriver with anti-detection."""
    import undetected_chromedriver as uc

    options = uc.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--start-maximized")

    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
    ]
    options.add_argument(f"user-agent={random.choice(user_agents)}")

    if stealth_mode:
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1920,1080")

    driver = uc.Chrome(options=options, use_subprocess=True)
    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return driver


class TGStatParser(BaseParser):
    source_name = "tgstat"

    def __init__(self, channel_url: str, driver=None, embedder=None):
        super().__init__(embedder=embedder)
        self.channel_url = channel_url
        self.driver = driver
        self._owns_driver = False

    def _ensure_driver(self):
        if self.driver is None:
            self.driver = init_driver(stealth_mode=True)
            self._owns_driver = True

    def poll_once(self) -> int:
        """Fetch the page once and save any new messages."""
        self._ensure_driver()
        new_count = 0

        try:
            self.driver.get(self.channel_url)
            WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.TAG_NAME, "body"))
            )
            html = self.driver.page_source
            messages = extract_messages_from_html(html)

            for msg in messages:
                saved = self.save_news(
                    news_id=msg["news_id"],
                    text=msg["text"],
                    source=self.source_name,
                )
                if saved:
                    new_count += 1

        except TimeoutException:
            logger.warning("TGStat page load timed out")
        except Exception as e:
            logger.error(f"TGStat poll error: {e}")

        return new_count

    def run(self):
        """Continuous monitoring loop."""
        logger.info(f"TGStat parser started, polling every {settings.parser.timeout}s")
        try:
            while True:
                new_count = self.poll_once()
                logger.info(f"TGStat poll complete: {new_count} new messages")
                time.sleep(settings.parser.timeout)
        finally:
            if self._owns_driver and self.driver:
                self.driver.quit()
                logger.info("TGStat driver closed")

    def parse_history(self, n_messages: int = 100) -> list[dict]:
        """Scroll and parse historical messages."""
        self._ensure_driver()
        self.driver.get(self.channel_url)
        time.sleep(3)

        messages = []
        message_ids = set()
        scrolls = 0

        while len(messages) < n_messages and scrolls < 50:
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(3)

            try:
                show_more = WebDriverWait(self.driver, 5).until(
                    EC.element_to_be_clickable((By.CLASS_NAME, "min-width-220px"))
                )
                show_more.click()
                time.sleep(3)
            except (TimeoutException, NoSuchElementException):
                break

            html = self.driver.page_source
            for msg in extract_messages_from_html(html):
                if msg["news_id"] not in message_ids:
                    messages.append(msg)
                    message_ids.add(msg["news_id"])

            scrolls += 1

        logger.info(f"Parsed {len(messages)} historical messages")
        return messages
