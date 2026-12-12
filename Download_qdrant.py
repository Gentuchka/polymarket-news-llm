from os import getenv
from qdrant_client import QdrantClient
import json
from dotenv import load_dotenv
load_dotenv()

# Параметры подключения
QDRANT_URL = getenv("QDRANT_URL")
QDRANT_API_KEY = getenv("QDRANT_API_KEY")
COLLECTION_NAME = "news_archive"
OUTPUT_FILE = "qdrant_dump.jsonl"
# Подключаемся к облачному Qdrant
client = QdrantClient(
    url=QDRANT_URL,
    api_key=QDRANT_API_KEY
)

offset = None
count = 0

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    while True:
        scroll_result, offset = client.scroll(
            collection_name=COLLECTION_NAME,
            limit=500,               # количество точек за запрос
            offset=offset,
            with_payload=True,
            with_vectors=True        # False, если векторы не нужны
        )

        for point in scroll_result:
            f.write(json.dumps(point.dict(), ensure_ascii=False) + "\n")
            count += 1

        if offset is None:
            break

print(f"✅ Дамп завершён. Сохранено {count} точек в {OUTPUT_FILE}")
