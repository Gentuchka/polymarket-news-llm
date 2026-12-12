from multiprocessing import Process
from qdrant_client import QdrantClient
import redis
import os
from dotenv import load_dotenv

from parser_module.tgstat_parser import monitor_live, init_driver
from parser_module.RSS_parse import monitor_rss
from llm_module.llm_processor import Llm_processor
from bot_module.polymarket_bot import NewsBot
from utils.initializer import init_embedder
from utils.initializer import init_qdrant
from utils.initializer import init_redis
load_dotenv()



def monitor_wrapper():
    print("[i] Connecting to Redis and Qdrant...")
    q = QdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY")
    )
    r = redis.Redis(
        host=os.getenv("REDIS_HOST"),
        port=int(os.getenv("REDIS_PORT")),
        username=os.getenv("REDIS_USERNAME"),
        password=os.getenv("REDIS_PASSWORD"),
        decode_responses=True
    )
    print("[i] Qdrant and Redis connected")

    # channels = ["disclosetv", 'realDonaldTrump_en']  # <-- Убедись, что ты подписан на этот канал!
    tgstat_url = os.getenv("CHANNEL_URL")
    driver = init_driver() 
    monitor_live(r, q, tgstat_url, driver)
    print("[√] Telegram monitor is running.")

def rss_wrapper():
    r = redis.Redis(
        host=os.getenv("REDIS_HOST"),
        port=int(os.getenv("REDIS_PORT")),
        username=os.getenv("REDIS_USERNAME"),
        password=os.getenv("REDIS_PASSWORD"),
        decode_responses=True
    )

    q = QdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY")
    )

    feeds = [
        ("https://www.coindesk.com/arc/outboundfeeds/rss/", "Coindesk"),
        ("https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en", "Google News")
    ]

    monitor_rss(r, q, feeds)

def process_news_wrapper():
    r = init_redis()
    q = init_qdrant()
    embedder = init_embedder()
    llm_processor = Llm_processor(q, r, embedder)
    llm_processor.process_news_loop()

def telegram_bot():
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


def main():
    channel_url = os.getenv("CHANNEL_URL")
    p1 = Process(target=monitor_wrapper)
    p2 = Process(target=process_news_wrapper)
    p3 = Process(target=telegram_bot)
    p4 = Process(target=rss_wrapper)

    p1.start()
    print("[√] Парсер запущен")

    p4.start()
    print("[√] RSS парсер запущен")

    p2.start()
    print("[√] Обработчик LLM запущен")

    p3.start()
    print("[√] Телеграм бот запущен")

    p1.join()
    p2.join()
    p3.join()
    p4.join()


def check():
    from utils.structure import PricePrediction, News, Event
    from utils.initializer import init_embedder, init_qdrant, init_redis 
    from llm_module.state import state_check

    state_check()

if __name__ == "__main__":
    check()
