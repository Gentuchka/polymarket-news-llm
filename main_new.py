"""
Data collection pipeline — parsers + Polymarket dumper.

Processes:
    1. RSS parser        (news → SQLite)
    2. TGStat parser     (news → SQLite)
    3. DiscloseTV parser (news → SQLite)
    4. Polymarket dumper  (events + markets + snapshots → SQLite)

Each process is monitored. If it crashes:
    - Immediately logged with full traceback (via wrapper)
    - Restarted automatically up to MAX_RESTARTS times
    - After that — marked DEAD and you see it in the status line
"""

import logging
import signal
import sys
import time
import traceback
from multiprocessing import Process

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("main")

MAX_RESTARTS = 3
MONITOR_INTERVAL = 3  # seconds between health checks


# ═══════════════════════ Process targets ═══════════════════════


def _safe_run(name: str, target_fn):
    """Wrapper that catches and logs any exception with full traceback."""
    try:
        target_fn()
    except Exception:
        logger.error(f"💥 [{name}] CRASHED:\n{traceback.format_exc()}")
        sys.exit(1)


def rss_target():
    from config import settings
    from parser_module.rss_parser import RSSParser

    feeds = [(url, "rss") for url in settings.parser.rss_feeds]
    feeds += [
        ("https://news.google.com/rss/topics/CAAqIggKIhxDQkFTRHdvSkwyMHZNR054ZERrd0VnSmxiaWdBUAE?hl=en-US&gl=US&ceid=US:en", "Google News Trump"),
        ("https://news.google.com/rss/topics/CAAqJAgKIh5DQkFTRUFvS0wyMHZNRjk0Tm1RMWVCSUNaVzRvQUFQAQ?hl=en-US&gl=US&ceid=US:en", "Google News Ukraine"),
        ("https://news.google.com/rss/topics/CAAqKAgKIiJDQkFTRXdvTkwyY3ZNVEZpZUdNMk5UWjJOaElDWlc0b0FBUAE?hl=en-US&gl=US&ceid=US:en", "Google News OpenAI"),
    ]
    RSSParser(feeds=feeds).run()


def tgstat_target():
    from config import settings
    from parser_module.tgstat_parser_new import TGStatParser

    url = settings.parser.tgstat_channel_url
    if not url:
        logger.warning("CHANNEL_URL not set — TGStat parser disabled")
        return
    TGStatParser(channel_url=url).run()


def disclosetv_target():
    from parser_module.disclosetv_parser_new import DisclosetvParser

    DisclosetvParser().run()


def dumper_target():
    from polymarket_dumper.dumper import run_dumper

    embedder = None
    try:
        from sentence_transformers import SentenceTransformer
        from config import settings

        embedder = SentenceTransformer(settings.llm.embedding_model)
        logger.info("Dumper: embedder loaded")
    except Exception as e:
        logger.warning(f"Dumper: no embedder ({e})")
    run_dumper(embedder=embedder)


# ═══════════════════════ Process manager ═══════════════════════


class ManagedProcess:
    """Wraps a Process with restart tracking and status."""

    def __init__(self, name: str, target_fn):
        self.name = name
        self.target_fn = target_fn
        self.restarts = 0
        self.proc: Process | None = None
        self.dead = False

    def start(self):
        self.proc = Process(
            target=_safe_run, args=(self.name, self.target_fn), daemon=True
        )
        self.proc.start()
        logger.info(f"▶ {self.name} started (pid={self.proc.pid})")

    def check(self) -> bool:
        """Returns True if alive. Handles crash/restart."""
        if self.dead or self.proc is None:
            return False
        if self.proc.is_alive():
            return True

        # Process died
        code = self.proc.exitcode
        if code == 0:
            logger.info(f"✓ {self.name} exited normally")
            self.dead = True
            return False

        logger.error(f"💥 {self.name} DIED (exit code {code})")

        if self.restarts < MAX_RESTARTS:
            self.restarts += 1
            logger.warning(
                f"↻ Restarting {self.name} ({self.restarts}/{MAX_RESTARTS})..."
            )
            self.start()
            return True
        else:
            logger.critical(
                f"✖ {self.name} DEAD — exceeded {MAX_RESTARTS} restarts"
            )
            self.dead = True
            return False

    @property
    def status(self) -> str:
        if self.dead:
            return "DEAD"
        if self.proc and self.proc.is_alive():
            return "OK"
        return "???"


def main():
    from db.database import init_db

    init_db()
    logger.info("Database initialized")

    managed = [
        ManagedProcess("rss_parser", rss_target),
        ManagedProcess("tgstat_parser", tgstat_target),
        ManagedProcess("disclosetv_parser", disclosetv_target),
        ManagedProcess("polymarket_dumper", dumper_target),
    ]

    for mp in managed:
        mp.start()

    def shutdown(sig, frame):
        logger.info("Shutting down...")
        for mp in managed:
            if mp.proc and mp.proc.is_alive():
                mp.proc.terminate()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    logger.info("Monitor running — Ctrl+C to stop\n")

    try:
        while True:
            time.sleep(MONITOR_INTERVAL)

            for mp in managed:
                mp.check()

            # Status line
            parts = [f"{mp.name}={mp.status}" for mp in managed]
            alive = sum(1 for mp in managed if mp.status == "OK")
            logger.info(f"[{alive}/{len(managed)} alive] {' | '.join(parts)}")

            if all(mp.dead for mp in managed):
                logger.critical("All processes dead — exiting")
                sys.exit(1)

    except KeyboardInterrupt:
        shutdown(None, None)


if __name__ == "__main__":
    main()
