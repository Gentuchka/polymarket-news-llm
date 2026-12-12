import json
from typing import List
from dotenv import load_dotenv
import os
import time
import redis
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, MatchValue, FieldCondition, PointStruct
from qdrant_client import models
from sentence_transformers import SentenceTransformer
from datetime import datetime

from llm_module.llm import Llm 

load_dotenv()



class Llm_processor:

    def __init__(self, q, r, embedder):
        """Initialize the LLM processor with debug prints."""
        
        self.q = q
        self.r = r
        self.embedder = embedder


        print("\n🧠 Initializing LLM...")
        try:
            self.model = Llm(os.getenv('DEEPSEEK_API_TOKEN'), debug=True)
            print("✅ LLM initialized successfully!")
        except Exception as e:
            print(f"❌ LLM initialization failed: {str(e)}")
            raise

        print("\n" + "="*50)
        print("🚀 LLM Processor ready to use!")
        print("="*50 + "\n")


    def classify_event(self, vector, top_k: int = 3) -> List[str]:
        """Classify news to related events using RAG"""
        results = self.q.search(
            collection_name="events",
            query_vector=vector,
            limit=top_k
        )
        return [res.id for res in results]

    def get_context_from_event(self, event_id, threshold: float = 0.7):
        # Retrieve context from news archive
        event_point = self.q.retrieve(
            collection_name="events",
            ids=[event_id],  # число — это твой event_id
            with_vectors=True,
        )[0]
        query_vector = event_point.vector
        context_ids = self.q.search(
            collection_name="news_archive",
            query_vector=query_vector,
            limit=5,  # Get top 5 similar news
            score_threshold=threshold
        )

        context_ids = [hit.id for hit in context_ids]
        return context_ids

    def get_context(self, event_info, threshold: float = 0.7, cached_context: bool = True):
        if cached_context and 'top_news' in event_info.payload:
            context_ids = event_info.payload['top_news']
        else:
            context_ids = self.get_context_from_event(event_info.id, threshold)

        _context = self.q.retrieve(
            collection_name="news_archive",
            ids=context_ids,
            with_vectors=False,
            with_payload=True
        )
        # Объединяем контекст
        context = ' '.join(item.payload['text'] for item in _context if 'text' in item.payload)
        return context

    def process_news(self, news, threshold: float = 0.7, cached_context: bool = True):
            full_text = news.get('full_text', '')
            text = news["text"]
            if full_text != '':
                text = ("Title: " + text + "\nNews: " + full_text[:500])
            news_id = news['news_id']
            vector = self.embedder.encode(text).tolist()

            event_ids = self.classify_event(vector)
            for event_id in event_ids:
                try:

                    event_info = self.q.retrieve(
                        collection_name="events",
                        ids = [event_id],
                        with_payload=True,
                    )[0]
                except Exception as e:
                    print(f"❌ Error retrieving event {event_id} in process_news: {str(e)}")
                    continue

                context = self.get_context(event_info, threshold, cached_context)
                
                # Получаем исходные данные
                outcomePrices = event_info.payload['outcomePrices']
                # Более простое решение, если формат строго такой
                outcomePrices = outcomePrices.strip('[]').split(',')
                outcomePrices = [float(price.strip().strip('"').strip("'")) for price in outcomePrices]
                
                outcomes = event_info.payload['outcomes']
                question = event_info.payload['title']
                image = event_info.payload['image']
                title = event_info.payload['title']
                ticker = event_info.payload['ticker']
                end_date = event_info.payload['endDate']
                # time_added_in_qdrant = event_info.payload['time_added']

                if not ticker:
                    ticker = event_info.payload['slug']
                
                link = f"https://polymarket.com/event/{ticker}"
                # Получаем прогноз — теперь это полноценный объект PricePrediction
                prediction = self.model.analyze_news(text, context, question, outcomePrices, outcomes)

                # Кидаем в очередь Redis
                self.r.rpush('processed_news_queue', json.dumps({
                    "id": news_id,
                    "news_text": text,
                    "event_id": event_id,
                    'title': title,
                    'link': link,
                    "context": context,
                    'image': image,
                    "outcome_prices": outcomePrices,
                    "end_date": end_date,
                    # "time_added_in_qdrant": time_added_in_qdrant,
                    "prediction": {
                        "direction": prediction.direction,
                        "confidence": prediction.confidence,
                        "magnitude": prediction.magnitude
                    }
                }))
                try:
                    # Сохраняем в архив
                    self.q.upsert(
                        collection_name="news_archive",
                        points=[PointStruct(
                            id=news_id,
                            vector=vector,
                            payload={
                                "text": text,
                                "event_id": event_id,
                                "prediction": prediction.model_dump()  # можно сохранить всю структуру
                            }
                        )]
                    )
                except Exception as e:
                    print(f"❌ Error saving news to Qdrant: {str(e)}")
                    continue



    def process_news_loop(self, threshold: float = 0.7):
        """Process incoming news from Redis queue, classify events, analyze with LLM, and store results."""
        counter = 0
        while True:
            result = self.r.blpop("raw_news_queue", timeout=10)
            if result is None:
                print("No new news to process. Waiting...")
                continue
            news_json = result[1]  # result is a tuple (key, value)
            try:
                news = json.loads(news_json)
            except json.JSONDecodeError as e:
                print(f"Error decoding JSON from Redis: {e}")
                continue
            print(f"Processing news: {news['text'][:60]}...")
            self.process_news(news, threshold)
            counter += 1
            time.sleep(5)  # Avoid busy loop



# -------- Start processors --------
if __name__ == "__main__":

    processor = Llm_processor()
    # processor.update_event_news_cache()  # Initial cache update
    print("Starting news processing loop...")
    processor.process_news_loop()
