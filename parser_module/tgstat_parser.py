import os
import time
from dotenv import load_dotenv
import json
import requests
from bs4 import BeautifulSoup
from typing import Set
import random
import redis
from tqdm import tqdm
# import win32gui, win32con
from qdrant_client.http import models
from qdrant_client import QdrantClient
from sentence_transformers import SentenceTransformer
from qdrant_client.http.models import Filter, FieldCondition, MatchValue
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
import undetected_chromedriver as uc

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

load_dotenv()


# Настройки смотри в config.env ёпта

def extract_messages_from_html(html: str):
    soup = BeautifulSoup(html, 'lxml')
    messages = []

    # Находим все контейнеры постов
    post_divs = soup.find_all("div", class_="post-container")

    for div in post_divs:
        # Получаем ID поста из атрибута id
        post_id_attr = div.get("id")
        if not post_id_attr or not post_id_attr.startswith("post-"):
            continue

        news_id = post_id_attr.replace("post-", "").strip()

        # Извлекаем текст из div с class="post-text"
        post_text_div = div.find("div", class_="post-text")
        if post_text_div:
            text = post_text_div.get_text(separator="\n", strip=True)
        else:
            text = ""

        messages.append({
            "news_id": news_id,
            "text": text
        })

    return messages

def init_driver_old():
    options = uc.ChromeOptions()
    profile_path = os.path.expanduser(r"~/AppData/LocalGoogle/Chrome/User Data")
    options.add_argument(f"--user-data-dir={profile_path}")
    options.add_argument("--profile-directory=Default")
    driver = uc.Chrome(options=options)
    driver.set_page_load_timeout(30)
    return driver

def init_driver(stealth_mode=False):
    options = uc.ChromeOptions()
    
    # Базовые настройки для маскировки
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-infobars")
    options.add_argument("--start-maximized")


    
    # Рандомный User-Agent
    user_agents = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    ]
    options.add_argument(f"user-agent={random.choice(user_agents)}")
    
    # Headless-режим (если нужен)
    if stealth_mode:
        options.add_argument("--headless=new")  # Новый headless-режим Chrome
        # options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
    
    # Инициализация undetected_chromedriver
    driver = uc.Chrome(
        options=options,
        use_subprocess=True,  # Лучшая изоляция процессов
    )
    
    # Дополнительная маскировка (не всегда нужно, но можно добавить)
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

    time.sleep(0.1)
    # Сворачиваем окно
    # window = win32gui.GetForegroundWindow()
    # win32gui.ShowWindow(window, win32con.SW_MINIMIZE)

    return driver


def parse_history(driver, channel_link: str, n_messages: int = 100):
    DELAY = 3
    driver.get(channel_link)
    time.sleep(DELAY)

    messages = []
    message_ids = set()
    scrolls = 0

    while len(messages) < n_messages:
        # Скроллим вниз
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(DELAY)

        # Пробуем нажать "Показать больше", если кнопка существует
        try:
            show_more_button = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.CLASS_NAME, "min-width-220px"))
            )
            show_more_button.click()
            print("Кликнута кнопка 'Показать больше'")
            time.sleep(DELAY)
        except (TimeoutException, NoSuchElementException):
            print("Кнопка 'Показать больше' не найдена — возможно, всё загружено.")
            # Можно выйти досрочно, если больше нечего грузить
            break

        # Парсим текущие посты
        html = driver.page_source
        new_msgs = extract_messages_from_html(html)

        for msg in new_msgs:
            if msg["news_id"] not in message_ids:
                messages.append(msg)
                message_ids.add(msg["news_id"])

        scrolls += 1
        if scrolls > 50:
            print("Ограничение по количеству скроллов достигнуто.")
            break

    print(f"Спарсено сообщений: {len(messages)}")
    return messages


def monitor_live(r, q: QdrantClient, channel_link: str, driver ):
    """Мониторинг новых сообщений с использованием Selenium, с хранением в Redis."""

    seen_ids = set()

    while True:
        # Используем Selenium для получения страницы
        driver.get(channel_link)

        # Ждем загрузки страницы (можно настроить под конкретный сайт)
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.TAG_NAME, 'body')))

        # Получаем HTML после полной загрузки
        html = driver.page_source

        messages = extract_messages_from_html(html)

        new_count = 0
        for msg in tqdm(messages):
            news_id = msg["news_id"]
            if news_id in seen_ids:
                continue

            exists = q.retrieve(
                collection_name="news_archive",
                ids=[int(elem) for elem in news_id],
                with_payload=False
            )

            exists = len(exists) > 0

            if not exists and len(seen_ids) > 25:
                seen_ids.add(news_id)
                r.rpush("raw_news_queue", json.dumps(msg))
                print(f"[+] Новое сообщение: {msg['text'][:60]}...")
                new_count += 1
        print(f"[√] Проверка завершена: {new_count} новых сообщений.")

        timeout = int(os.getenv("PARSER_TIMEOUT"))
        time.sleep(timeout)

def save_history_to_qdrant(q, embedder, messages):
    """Сохраняем историю сообщений в Qdrant."""
    points = []
    for msg in messages:
        vector = embedder.encode(msg["text"]).tolist()
        points.append(models.PointStruct(
            id=int(msg["news_id"]),
            vector=vector,
            payload={
                "text": msg["text"]
            }
        ))
    if not q.collection_exists("news_archive"):
        q.create_collection(
            collection_name="news_archive",
            vectors_config=models.VectorParams(size=768, distance=models.Distance.COSINE),
        )
        print(f"Created new collection 'news_archive'")

    if points:
        q.upsert(
            collection_name='news_archive',
            points=points,
            wait=True
        )
        print(f"Добавлено {len(points)} сообщений в Qdrant.")



if __name__ == "__main__":
    r = redis.Redis(
        host=os.getenv("REDIS_HOST"),
        port=int(os.getenv("REDIS_PORT")),
        decode_responses=True,
        username=os.getenv("REDIS_USERNAME"),
        password=os.getenv("REDIS_PASSWORD"),
    )
    q = QdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY"),
    )
    print("   → Using REMOTE Qdrant")

    driver = init_driver()
    
    tgstat_url = os.getenv("CHANNEL_URL")
    # # msgs = parse_history(driver, os.getenv("CHANNEL_URL"), 200)
    # # print(len(msgs), "messages parsed from history.")
    # json.dump(msgs, open("tgstat_history.json", "w", encoding="utf-8"), ensure_ascii=False, indent=4)
    # msg = json.load(open("tgstat_history.json", "r", encoding="utf-8"))
    # model_name = 'all-mpnet-base-v2'
            
    # embedder = SentenceTransformer(model_name)

    # save_history_to_qdrant(q, embedder, msg)

    monitor_live(r, q, tgstat_url, driver)

    print("History parsed and pushed to Redis.")
