from typing import List, Dict, Any, Set
from qdrant_client import QdrantClient
from qdrant_client.http import models

def prepare_qdrant_collection(q: QdrantClient) -> None:
    """Ensure Qdrant collection exists with proper configuration"""
    if not q.collection_exists("events"):
        q.create_collection(
            collection_name="events",
            vectors_config=models.VectorParams(size=768, distance=models.Distance.COSINE),
        )
        print(f"Created new collection 'events'")

def get_existing_event_ids(q: QdrantClient, limit=1000) -> Set[int]:
    """Retrieve set of already stored event IDs"""
    existing_ids = set()
    next_offset = None
    
    while True:
        # !!!!!!!!вынести это в qdrant_interaction
        records, next_offset = qdrant_find_from_events(q, limit)
        existing_ids.update(int(record.id) for record in records)
        
        if next_offset is None:
            break
            
    print(f"Found {len(existing_ids)} existing events in collection")
    return existing_ids

def upsert_to_qdrant_events(q: QdrantClient, batch) -> None:
    q.upsert(
                collection_name='events',
                points=batch,
                wait=True
            )

def qdrant_find_from_events(q, limit):
    records, next_offset = q.scroll(
            collection_name="events",
            limit=limit,
            with_payload=False,
            with_vectors=False,
            offset=next_offset
        )
    return records, next_offset