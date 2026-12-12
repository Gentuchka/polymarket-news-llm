import redis
import json
import os
from dotenv import load_dotenv

load_dotenv()

redis_client = redis.Redis(
        host=os.getenv("REDIS_HOST"),
        port=int(os.getenv("REDIS_PORT")),
        username=os.getenv("REDIS_USERNAME"),
        password=os.getenv("REDIS_PASSWORD"),
        decode_responses=True
    )

test_message = {
  "id": "news_001",
  "news_text": "The Federal Reserve announced it will keep interest rates unchanged this quarter.",
  "context": "This decision comes amid signs of cooling inflation and slowing job growth.",
  "prediction": {
    "direction": "down",
    "confidence": 0.87,
    "magnitude": 0.45
  },
  "image": "https://example.com/fed-image.jpg",
  "link": "https://news.example.com/fed-decision",
  "title": "Fed Holds Rates Steady",
  "outcome_prices": {
    "Yes": 0.42,
    "No": 0.58
  }

}

# Push JSON string to Redis list 'processed_news'
redis_client.rpush("processed_news_queue", json.dumps(test_message))

print("Test message pushed to Redis.")
