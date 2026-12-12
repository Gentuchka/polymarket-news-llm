from datetime import datetime
import os
import json
import time
import logging
import threading
import redis
from dotenv import load_dotenv
from telegram import Update, Bot
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes
from telegram.error import TelegramError
import asyncio

# Load .env variables
load_dotenv()

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

class NewsBot:
    def __init__(self, telegram_token, redis_conf, chat_id_file="chat_ids.json"):
        self.telegram_token = telegram_token
        self.chat_id_file = chat_id_file
        self.redis_key = "processed_news_queue"
        self.chat_ids = self._load_chat_ids()

        # Telegram bot and application
        self.bot = Bot(token=telegram_token)
        self.app = ApplicationBuilder().token(telegram_token).build()
        self.app.add_handler(CommandHandler("start", self._register_chat))

        # Redis client
        self.redis = redis.Redis(
            host=redis_conf["host"],
            port=int(str(redis_conf["port"]).strip(",")),
            username=redis_conf["username"],
            password=redis_conf["password"],
            decode_responses=True,
        )

        self.running = False

    def _load_chat_ids(self):
        if os.path.exists(self.chat_id_file):
            try:
                with open(self.chat_id_file, 'r') as f:
                    return set(json.load(f))
            except Exception:
                return set()
        return set()

    def _save_chat_ids(self):
        with open(self.chat_id_file, 'w') as f:
            json.dump(list(self.chat_ids), f)

    async def _register_chat(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        chat_id = update.effective_chat.id
        if chat_id not in self.chat_ids:
            self.chat_ids.add(chat_id)
            self._save_chat_ids()
            logging.info(f"Registered chat ID: {chat_id}")
        await context.bot.send_message(chat_id=chat_id, text="✅ Вы подписались на новости.")

    def start(self):
        self.running = True
        threading.Thread(target=self._poll_redis, daemon=True).start()
        logging.info("Starting polling...")
        self.app.run_polling()

    def stop(self):
        self.running = False
        logging.info("Bot stopped.")

    def _poll_redis(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        while self.running:
            try:
                item = self.redis.blpop(self.redis_key, timeout=5)
                if item:
                    _, raw_message = item
                    loop.run_until_complete(self._process_and_send(raw_message))
            except redis.RedisError as e:
                logging.error(f"Redis error: {e}")
                time.sleep(5)
            except Exception as e:
                logging.error(f"Unexpected error: {e}")
                time.sleep(5)

    async def _process_and_send(self, raw_message):
        try:
            data = json.loads(raw_message)

            text = data["news_text"]
            context = data["context"]
            prediction = data["prediction"]
            image = data["image"]
            direction = prediction["direction"]
            confidence = prediction["confidence"]
            magnitude = prediction["magnitude"]
            link = data["link"]
            title = data["title"]
            outcomePrices = data["outcome_prices"]
            # time_added_in_qdrant = data["time_added_in_qdrant"]
            end_date = data["end_date"]
            current_time = datetime.fromtimestamp(time.time())


            if direction == "no_change":
                return

            caption = (
                f"*Title:* [{title}]({link})\n"
                f"*Text:* {text}\n\n"
                f"Outcome prices: {outcomePrices}\n"
                # f"Time added in dataset: `{time_added_in_qdrant}`\n"
                f"End date: `{end_date}`\n"
                f"Current time: `{current_time.isoformat()}`\n"
                f"📊 *Prediction:*\n"
                f"  • Direction: *{direction}*\n"
                f"  • Confidence: `{confidence}`\n"
                f"  • Magnitude: `{magnitude}`\n"
            )

            for chat_id in self.chat_ids:
                try:
                    if image:
                        await self.bot.send_photo(
                            chat_id=chat_id,
                            photo=image,
                            caption=caption,
                            parse_mode='Markdown'
                        )
                        logging.info(f"Sent photo to chat {chat_id}")
                    else:
                        await self.bot.send_message(
                            chat_id=chat_id,
                            text=caption,
                            parse_mode='Markdown'
                        )
                        logging.info(f"Sent message to chat {chat_id}")
                except TelegramError as e:
                    logging.error(f"Failed to send to {chat_id}: {e}")

        except Exception as e:
            logging.error(f"Error processing message: {e}\nRaw: {raw_message}")


def main():
    bot = NewsBot(
        telegram_token=os.getenv("TELEGRAM_TOKEN"),
        redis_conf={
            "host": os.getenv("REDIS_HOST"),
            "port": os.getenv("REDIS_PORT"),
            "username": os.getenv("REDIS_USERNAME"),
            "password": os.getenv("REDIS_PASSWORD"),
        }
    )
    bot.start()


if __name__ == '__main__':
    main()
