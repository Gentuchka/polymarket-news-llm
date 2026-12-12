"""
Telegram bot — polls predictions from SQLite instead of Redis.

Sends new predictions (direction != no_change) to subscribed chats.
"""

import asyncio
import json
import logging
import os
import threading
import time

from dotenv import load_dotenv
from sqlalchemy import select, func
from telegram import Bot, Update
from telegram.error import TelegramError
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

from config import settings
from db.database import get_session
from db.models import Prediction, Event, Market, News

load_dotenv()
logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


class NewsBotSQL:
    """Polls predictions table for unsent entries and dispatches to Telegram."""

    def __init__(self, telegram_token: str, chat_id_file: str = "chat_ids.json"):
        self.telegram_token = telegram_token
        self.chat_id_file = chat_id_file
        self.chat_ids = self._load_chat_ids()
        self.last_sent_prediction_id = self._get_max_prediction_id()

        self.bot = Bot(token=telegram_token)
        self.app = ApplicationBuilder().token(telegram_token).build()
        self.app.add_handler(CommandHandler("start", self._register_chat))

        self.running = False

    # ──────────────── Chat ID management ────────────────

    def _load_chat_ids(self) -> set:
        if os.path.exists(self.chat_id_file):
            try:
                with open(self.chat_id_file, "r") as f:
                    return set(json.load(f))
            except Exception:
                return set()
        return set()

    def _save_chat_ids(self):
        with open(self.chat_id_file, "w") as f:
            json.dump(list(self.chat_ids), f)

    async def _register_chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        if chat_id not in self.chat_ids:
            self.chat_ids.add(chat_id)
            self._save_chat_ids()
            logger.info(f"Registered chat ID: {chat_id}")
        await context.bot.send_message(
            chat_id=chat_id, text="✅ Вы подписались на новости."
        )

    # ──────────────── Prediction polling ────────────────

    def _get_max_prediction_id(self) -> int:
        """Get the current max prediction ID so we only send new ones."""
        session = get_session()
        try:
            result = session.execute(select(func.max(Prediction.id))).scalar()
            return result or 0
        finally:
            session.close()

    def _fetch_new_predictions(self) -> list[dict]:
        """Fetch predictions with id > last_sent, join with event/market/news."""
        session = get_session()
        try:
            rows = (
                session.execute(
                    select(Prediction)
                    .where(Prediction.id > self.last_sent_prediction_id)
                    .order_by(Prediction.id)
                    .limit(50)
                )
                .scalars()
                .all()
            )

            results = []
            for pred in rows:
                # Skip no_change predictions
                if pred.direction == "no_change":
                    self.last_sent_prediction_id = pred.id
                    continue

                # Load related data
                news = session.get(News, pred.news_id)
                event = session.get(Event, pred.event_id) if pred.event_id else None
                market = session.get(Market, pred.market_id) if pred.market_id else None

                # Build message data
                ticker = (event.ticker or event.slug or "") if event else ""
                link = f"https://polymarket.com/event/{ticker}" if ticker else ""
                outcome_prices = json.loads(pred.outcome_prices_at_prediction) if pred.outcome_prices_at_prediction else []

                results.append({
                    "prediction_id": pred.id,
                    "news_text": news.text if news else "",
                    "title": event.title if event else "",
                    "link": link,
                    "image": event.image if event else None,
                    "outcome_prices": outcome_prices,
                    "end_date": event.end_date if event else "",
                    "direction": pred.direction,
                    "confidence": pred.confidence,
                    "magnitude": pred.magnitude,
                })

            return results
        finally:
            session.close()

    # ──────────────── Message formatting & sending ────────────────

    def _format_message(self, data: dict) -> str:
        from datetime import datetime

        current_time = datetime.now().isoformat()
        return (
            f"*Title:* [{data['title']}]({data['link']})\n"
            f"*Text:* {data['news_text']}\n\n"
            f"Outcome prices: {data['outcome_prices']}\n"
            f"End date: `{data['end_date']}`\n"
            f"Current time: `{current_time}`\n"
            f"📊 *Prediction:*\n"
            f"  • Direction: *{data['direction']}*\n"
            f"  • Confidence: `{data['confidence']}`\n"
            f"  • Magnitude: `{data['magnitude']}`\n"
        )

    async def _send_to_all(self, data: dict):
        caption = self._format_message(data)
        for chat_id in self.chat_ids:
            try:
                if data.get("image"):
                    await self.bot.send_photo(
                        chat_id=chat_id,
                        photo=data["image"],
                        caption=caption,
                        parse_mode="Markdown",
                    )
                else:
                    await self.bot.send_message(
                        chat_id=chat_id,
                        text=caption,
                        parse_mode="Markdown",
                    )
            except TelegramError as e:
                logger.error(f"Failed to send to {chat_id}: {e}")

    # ──────────────── Poll loop ────────────────

    def _poll_predictions(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        while self.running:
            try:
                predictions = self._fetch_new_predictions()
                for data in predictions:
                    loop.run_until_complete(self._send_to_all(data))
                    self.last_sent_prediction_id = data["prediction_id"]
            except Exception as e:
                logger.error(f"Poll error: {e}", exc_info=True)
            time.sleep(5)

    # ──────────────── Entry point ────────────────

    def start(self):
        self.running = True
        threading.Thread(target=self._poll_predictions, daemon=True).start()
        logger.info("Bot starting (SQL-backed)...")
        self.app.run_polling()

    def stop(self):
        self.running = False
        logger.info("Bot stopped.")
