import feedparser
import requests
import time
import os
import json
import uuid
from tqdm import tqdm
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue
from dotenv import load_dotenv
import redis
from datetime import datetime, timedelta, timezone
from dateutil.parser import parse, isoparse

load_dotenv()

import uuid
from bs4 import BeautifulSoup

def clean_html(text: str) -> str:
    """Удаляет HTML-теги и возвращает чистый текст"""
    return BeautifulSoup(text, "html.parser").get_text(separator=" ", strip=True)

def extract_entries_from_feed(feed, source_name):
    entries = []

    for entry in feed.entries:
        # Извлечение и очистка заголовка
        raw_title = entry.title if hasattr(entry, "title") else ""
        clean_title = clean_html(raw_title)

        # Извлечение и очистка основного текста (summary или content)
        if hasattr(entry, "content") and entry.content:
            raw_text = entry.content[0].value
        elif hasattr(entry, "summary"):
            raw_text = entry.summary
        else:
            raw_text = ""

        clean_text = clean_html(raw_text)

        news_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, clean_title))

        parsed = {
            "news_id": news_id,
            "text": clean_title,
            "link": entry.link if hasattr(entry, "link") else "",
            "date": entry.published if hasattr(entry, "published") else "",
            "full_text": f"{clean_title}. {clean_text}".strip(),
        }

        entries.append(parsed)

    return entries

def article_exists_in_qdrant(q: QdrantClient, news_id: str) -> bool:
    try:
        exists = q.retrieve(
            collection_name="news_archive",
            ids=[news_id],
            with_payload=False
        )
        return len(exists) > 0  # exists — это список точек
    except Exception as e:
        print(f"[!] Ошибка при поиске в Qdrant: {e}")
        return False

def is_news_older_than_5_min(news_time_iso):
    """
    Проверяет, прошло ли более 5 минут с момента создания новости.
    
    :param news_time_str: Строка времени в формате 'Fri, 18 Jul 2025 17:30:52 +0000'
    :return: True, если с момента создания новости прошло >5 минут, иначе False
    """
    try:
        # Получаем текущее время с часовым поясом UTC
        news_time = isoparse(news_time_iso)
        
        # Текущее время в том же часовом поясе
        current_time = datetime.now(news_time.tzinfo or timezone.utc)
        
        # Вычисляем разницу
        time_diff = current_time - news_time
        
        # Проверяем, превышает ли разница 5 минут
        return time_diff > timedelta(minutes=5)
        
    except Exception as e:
        print(f"Ошибка при обработке времени: {e}")
        return False  # или можно вернуть None/выбросить исключение

def monitor_rss(r, q: QdrantClient, feeds: list):
    """
    Мониторинг новых новостей по RSS.
    - r: Redis client
    - q: Qdrant client
    - feeds: список кортежей (url, source_name, is_coindesk: bool)
    """

    seen_ids = set()

    while True:
        new_count = 0
        for feed_url in feeds:

            feed = feedparser.parse(feed_url)

            messages = extract_entries_from_feed(feed, source_name)

            for msg in messages:
                id = msg["news_id"]
                title = msg["text"]
                msg['date'] = parse(msg['date']).isoformat()
                if id in seen_ids:
                    continue

                if not article_exists_in_qdrant(q, id) and not is_news_older_than_5_min(msg['date']):
                    seen_ids.add(id)
                    r.rpush("raw_news_queue", json.dumps(msg))

                    print("="*30)
                    print(f"[+] Новость: {title}...")
                    print(f"[+] ID: {id}")
                    print(f"[+] Источник: {source_name}")
                    print(f"[+] Ссылка: {msg['link']}")
                    print(f"[+] Дата: {msg['date']}")
                    print(f"[+] Текст: {msg['full_text']}...")
                    print("="*30)

                    new_count += 1
                time.sleep(1)

            time.sleep(int(os.getenv("PARSER_TIMEOUT", 10)))
        print(f"[√] Проверка завершена: {new_count} новых новостей.")

def main():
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
    feeds_map = {
        'Trump' : 'https://news.google.com/rss/topics/CAAqIggKIhxDQkFTRHdvSkwyMHZNR054ZERrd0VnSmxiaWdBUAE?hl=en-US&gl=US&ceid=US:en',
        'russo-ukraine-war' : 'https://news.google.com/rss/topics/CAAqJAgKIh5DQkFTRUFvS0wyMHZNRjk0Tm1RMWVCSUNaVzRvQUFQAQ?hl=en-US&gl=US&ceid=US:en',
        'openai': 'https://news.google.com/rss/topics/CAAqKAgKIiJDQkFTRXdvTkwyY3ZNVEZpZUdNMk5UWjJOaElDWlc0b0FBUAE?hl=en-US&gl=US&ceid=US:en',
        'coindesk': 'https://www.coindesk.com/arc/outboundfeeds/rss/',

    }
    feeds = [
        ("https://www.coindesk.com/arc/outboundfeeds/rss/", "Coindesk"),
        ("https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en", "Google News")
        
    ]

    monitor_rss(r, q, feeds)

if __name__ == "__main__":
    main()