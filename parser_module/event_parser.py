import json
import requests
import time
from datetime import datetime
from typing import List, Dict, Any, Set
from qdrant_client import QdrantClient
from qdrant_client.http import models
from sentence_transformers import SentenceTransformer
import os
from dotenv import load_dotenv
from utils.qdrant_interface import prepare_qdrant_collection, upsert_to_qdrant, upsert_to_qdrant_events
from utils.structure import Event
load_dotenv()

# Constants
POLITICAL_KEYWORDS = {
    'politics', 'political', 'election', 'president', 'trump', 'biden',
    'senate', 'congress', 'governor', 'democrat', 'republican',
    'primary', 'debate', 'policy', 'legislation', 'vote', 'poll'
}

def fetch_all_polymarket_events(delay = 0.1) -> List[Dict[str, Any]]:
    """Fetch all active Polymarket events with pagination"""
    url = "https://gamma-api.polymarket.com/events?closed=false"
    limit = 500
    offset = 0
    all_events = []

    while True:
        params = {"limit": limit, "offset": offset}
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()

        if not data:
            break

        all_events.extend(data)
        print(f"Fetched {len(data)} events (total: {len(all_events)})")
        offset += limit
        time.sleep(delay)

    
    return all_events

# def is_political_event(event: Dict[str, Any], check_volume: bool = True) -> bool:
#     """Check if event is political and has sufficient volume"""
#     # !!!!!!!!!Переписать это 
#     text_fields = [
#         event["title"].lower() if "title" in event else "",
#         event["description"].lower() if "description" in event else ""
#     ]
    
#     combined_text = ' '.join(text_fields)
#     has_volume = "volume" in event and event["volume"] > 100000
#     if check_volume:
#         return any(keyword in combined_text for keyword in POLITICAL_KEYWORDS) and has_volume
#     return any(keyword in combined_text for keyword in POLITICAL_KEYWORDS)

def is_political_event(event: Dict[str, Any], check_volume: bool = True, volume: int = 100_000) -> bool:
    """Check if event is political and (optionally) has sufficient volume."""
    title = event["title"].lower() if "title" in event else ""
    description = event["description"].lower() if "description" in event else ""
    combined_text = f"{title} {description}"

    is_political = any(keyword in combined_text for keyword in POLITICAL_KEYWORDS)
    has_volume = "volume" in event and event["volume"] > volume

    return is_political and (has_volume if check_volume else True)



def prepare_event_payload(event: Dict[str, Any], embedder) -> Dict[str, Any]:
    """Берёт данные из api по ивенту возвращает словарь для Qdrant"""
    event_new = Event(**event)
    return event_new.to_qdrant_payload(embedder)

def store_events_in_qdrant(q: QdrantClient, embedder, events: Event, batch_size: int = 100) -> None:
    """Store events in Qdrant collection, skipping existing ones"""
    
    if not events:
        print("No new events to add")
        return
    print(f"Found {len(events)} new events to add")
    points = []
    new_political_events = [e for e in events if is_political_event(e)]

    for event in new_political_events:
        point = prepare_event_payload(event, embedder)
        points.append(models.PointStruct(
            id=point["id"],
            vector=point["vector"],
            payload=point["payload"]
        ))

    if points:
        # batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i:i + batch_size]
            upsert_to_qdrant_events(q, batch)
            upsert_to_qdrant_events(q, batch)
            print(f"Added batch of {len(batch)} events ({i + len(batch)}/{len(points)})")

def update_events(q: QdrantClient, embedder: SentenceTransformer) -> None:

    prepare_qdrant_collection(q)

    print("\nFetching Polymarket events...")
    while True:

        all_events = fetch_all_polymarket_events()
        print(f"Total events available: {len(all_events)}")


        # Step 3: Process and store
        print("\nProcessing events...")
        store_events_in_qdrant(q, embedder, all_events)
        time.sleep(60)

def main():
    print("=== Polymarket Event Importer ===")
    q = QdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY")
    )
    # Step 1: Prepare collection
    prepare_qdrant_collection(q)
    
    # Step 2: Fetch events
    print("\nFetching Polymarket events...")
    all_events = fetch_all_polymarket_events()

    print(f"Total events available: {len(all_events)}")

    print("Initializing Sentence Transformer...")
    model_name = 'all-mpnet-base-v2'
    embedder = SentenceTransformer(model_name)

    # Step 3: Process and store
    print("\nProcessing events...")
    store_events_in_qdrant(q, embedder, all_events)

    hits, _ = q.scroll(collection_name="events", limit=5, with_payload=True, with_vectors=True)
    for point in hits:
        print(f"ID: {point.id}")
        print(f"Payload: {point.payload}")
        print("-" * 30)

if __name__ == "__main__":
    main()