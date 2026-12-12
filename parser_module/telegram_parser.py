"""
Telegram channel parser — writes directly to SQLite.

Monitors Telegram channels via Telethon and saves new messages.
"""

import asyncio
import logging
import os
import time
from typing import List

from telethon import TelegramClient, events
from telethon.tl.types import Message

from config import settings
from parser_module.base_parser import BaseParser, generate_news_id

logger = logging.getLogger(__name__)


class TelegramParser(BaseParser):
    source_name = "telegram"

    def __init__(self, channels: List[str], embedder=None):
        super().__init__(embedder=embedder)
        self.channels = channels
        self.api_id = settings.telegram.api_id
        self.api_hash = settings.telegram.api_hash
        self.session_name = "tg_monitor_session"
        self.client = None
        self.message_queue: asyncio.Queue = asyncio.Queue()
        self.processing = False
        self.rate_limit = settings.parser.telegram_rate_limit
        self.last_message_time = 0.0

    async def _process_message(self, msg_data: dict):
        """Process a single message with rate limiting."""
        now = time.time()
        elapsed = now - self.last_message_time
        delay = max(0, 60 / self.rate_limit - elapsed)
        if delay > 0:
            await asyncio.sleep(delay)

        saved = self.save_news(
            news_id=msg_data["news_id"],
            text=msg_data["text"],
            link=msg_data.get("link"),
            source=msg_data.get("source"),
            published_at=msg_data.get("date"),
            views=msg_data.get("views"),
        )
        if saved:
            logger.info(f"[telegram] New: {msg_data['text'][:60]}...")

        self.last_message_time = time.time()

    async def _message_worker(self):
        """Background worker that processes queued messages."""
        self.processing = True
        logger.info("Telegram message worker started")
        while self.processing:
            msg_data = await self.message_queue.get()
            try:
                await self._process_message(msg_data)
            except Exception as e:
                logger.error(f"Error processing telegram message: {e}")
            finally:
                self.message_queue.task_done()

    async def _event_handler(self, event: events.NewMessage.Event):
        """Handle new incoming messages from monitored channels."""
        message: Message = event.message
        if not message.text:
            return

        chat_username = getattr(event.chat, "username", None)
        if not chat_username:
            return

        msg_data = {
            "news_id": generate_news_id(message.text),
            "text": message.text,
            "date": message.date.isoformat(),
            "views": message.views or 0,
            "link": f"https://t.me/{chat_username}/{message.id}",
            "source": chat_username,
        }
        await self.message_queue.put(msg_data)

    async def start(self):
        """Connect to Telegram and start monitoring channels."""
        logger.info(f"Connecting to Telegram, monitoring {len(self.channels)} channels")
        self.client = TelegramClient(self.session_name, self.api_id, self.api_hash)
        await self.client.connect()

        if not await self.client.is_user_authorized():
            logger.warning("Telegram client is not authorized. Log in manually first.")
            return

        for channel in self.channels:
            self.client.add_event_handler(
                self._event_handler, events.NewMessage(chats=channel)
            )
            logger.info(f"Registered handler for channel: {channel}")

        asyncio.create_task(self._message_worker())
        logger.info("Telegram parser started, waiting for messages...")
        await self.client.run_until_disconnected()

    async def stop(self):
        """Gracefully stop monitoring."""
        self.processing = False
        await self.message_queue.join()
        if self.client:
            await self.client.disconnect()
        logger.info("Telegram parser stopped")

    def run(self):
        """Blocking entry point."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self.start())
        except KeyboardInterrupt:
            loop.run_until_complete(self.stop())
        finally:
            loop.close()
