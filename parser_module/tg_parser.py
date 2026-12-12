from telethon import TelegramClient, events
from telethon.tl.types import Message
import redis
import asyncio
import json
from qdrant_client import QdrantClient
import os
import time
from typing import List
import uuid
from dotenv import load_dotenv
# from ..llm_module.structure import News
load_dotenv()

class TelegramMonitor:
    def __init__(self, r, q: QdrantClient):
        self.r = r
        self.q = q
        self.api_id = os.getenv("TELEGRAM_API_ID")
        self.api_hash = os.getenv("TELEGRAM_API_HASH")
        self.session_name = "tg_monitor_session"
        self.client = None
        self.message_queue = asyncio.Queue()
        self.processing = False
        self.rate_limit = 20
        self.last_message_time = 0
        print("[i] TelegramMonitor initialized")

    async def process_message(self, msg_data: dict):
        print(f"[→] Processing message: {msg_data['text'][:60]}...")
        """Обработка сообщения с контролем скорости"""
        now = time.time()
        elapsed = now - self.last_message_time
        delay = max(0, 60 / self.rate_limit - elapsed)

        if delay > 0:
            print(f"[i] Sleeping for {delay:.2f}s due to rate limit...")
            await asyncio.sleep(delay)

        try:
            news_id = int(msg_data["news_id"])
            print(f"[→] Checking Qdrant for news_id={news_id}")
            exists = self.q.retrieve(
                collection_name="news_archive",
                ids=[news_id],
                with_payload=False
            )
            if not exists:
                print(f"[+] New message! Pushing to Redis: {msg_data['text'][:60]}...")
                self.r.rpush("raw_news_queue", json.dumps(msg_data))
            else:
                print(f"[≡] Duplicate message, skipping: {news_id}")
        except Exception as e:
            print(f"[!] Error while checking or pushing: {e}")

        self.last_message_time = time.time()

    async def message_worker(self):
        """Фоновый worker для обработки сообщений"""
        self.processing = True
        print("[√] Background message worker started")
        while self.processing:
            msg_data = await self.message_queue.get()
            try:
                await self.process_message(msg_data)
            except Exception as e:
                print(f"[!] Error in message worker: {e}")
            finally:
                self.message_queue.task_done()

    async def event_handler(self, event: events.NewMessage.Event):
        """Обработчик новых сообщений"""
        message: Message = event.message
        if not message.text:
            print("[≡] Empty message received, skipping")
            return

        chat_username = getattr(event.chat, "username", None)
        if not chat_username:
            print(f"[!] Chat username is None, skipping event: {event}")
            return

        msg_data = {
            "news_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, message.text)),
            "text": message.text,
            "date": message.date.isoformat(),
            "views": message.views or 0,
            "link": f"https://t.me/{chat_username}/{message.id}",
            "source": chat_username
        }
        print(f"[→] New message queued: {msg_data}")
        await self.message_queue.put(msg_data)

    async def start_monitoring(self, channels: List[str]):
        """Запуск мониторинга каналов"""
        print("[i] Connecting to TelegramClient...")
        try:
            self.client = TelegramClient(self.session_name, self.api_id, self.api_hash)
        except Exception as e:
            print(f"[!] Failed to create TelegramClient: {e}")
            return

        await self.client.connect()
        if not await self.client.is_user_authorized():
            print("[!] Client is not authorized. You may need to log in manually.")

        for channel in channels:
            print(f"[i] Registering handler for channel: {channel}")
            self.client.add_event_handler(
                self.event_handler,
                events.NewMessage(chats=channel)
            )

        asyncio.create_task(self.message_worker())

        print(f"[√] Monitoring started for {len(channels)} channel(s)")
        # await self.client.run_until_disconnected()

    async def stop_monitoring(self):
        """Остановка мониторинга"""
        self.processing = False
        await self.message_queue.join()
        if self.client:
            await self.client.disconnect()
        print("[x] Monitoring stopped")


def run_monitor(r, q: QdrantClient, channels: List[str]):
    """Запуск мониторинга в event loop"""
    print("[i] Initializing TelegramMonitor runner...")
    monitor = TelegramMonitor(r, q)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        loop.run_until_complete(monitor.start_monitoring(channels))
    except KeyboardInterrupt:
        print("[x] Keyboard interrupt. Stopping...")
        loop.run_until_complete(monitor.stop_monitoring())
    finally:
        loop.close()


if __name__ == '__main__':
    print("[i] Connecting to Redis and Qdrant...")
    q = QdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY")
    )
    r = redis.Redis(
        host=os.getenv("REDIS_HOST"),
        port=(os.getenv("REDIS_PORT")),
        username=os.getenv("REDIS_USERNAME"),
        password=os.getenv("REDIS_PASSWORD"),
        decode_responses=True
    )
    print("[i] Qdrant and Redis connected")

    channels = ["disclosetv", "kontingentprivate"]  # <-- Убедись, что ты подписан на этот канал!
    run_monitor(r, q, channels)
    print("[√] Telegram monitor is running.")
