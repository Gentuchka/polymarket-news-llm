import redis
import os
from qdrant_client import QdrantClient
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()

def init_redis(is_local: bool = False):
    """Initialize Redis connection with debug prints."""
    print("\n🔌 Initializing Redis connection...")

    try:
        if is_local:
            print("   → Using LOCAL Redis")
            r = redis.Redis(
                host="localhost",
                port=6379,
                decode_responses=True
            )
        else:
            r = redis.Redis(
                host=os.getenv("REDIS_HOST"),
                port=int(os.getenv("REDIS_PORT")),
                decode_responses=True,
                username=os.getenv("REDIS_USERNAME"),
                password=os.getenv("REDIS_PASSWORD"),
            )

            print("   → Using REMOTE Redis")
            
            if r.ping():
                print("✅ Redis connection successful!")
            else:
                raise ConnectionError("Redis ping failed")
    except Exception as e:
        print(f"❌ Redis connection failed: {str(e)}")
        raise
    return r

def init_qdrant(local: bool = False):
        # Initialize Qdrant
    print("\n🔌 Connecting to Qdrant...")
    try:
        if local:
            q = QdrantClient(
                host="localhost",
                port=6333,
                prefer_grpc=True,
            )
            print("   → Using LOCAL Qdrant")
        else:
            q = QdrantClient(
                url=os.getenv("QDRANT_URL"),
                api_key=os.getenv("QDRANT_API_KEY"),
            )
            print("   → Using REMOTE Qdrant")
        
        collections = q.get_collections()
        print(f"✅ Qdrant connection successful! Available collections: {collections.collections}")
    except Exception as e:
        print(f"❌ Qdrant connection failed: {str(e)}")
        raise
    return q

def init_embedder(model_name = 'all-mpnet-base-v2'):
    # Initialize Sentence Transformer
    print("\n🤖 Loading Sentence Transformer model...")
    try:
        embedder = SentenceTransformer(model_name)
        print(f"✅ Model '{model_name}' loaded successfully!")
        print(f"   → Embedding dimension: {embedder.get_sentence_embedding_dimension()}")
    except Exception as e:
        print(f"❌ Failed to load model: {str(e)}")
        raise
    
    return embedder


if __name__ == "__main__":
    # Example usage
    r = init_redis(is_local=False)
    q = init_qdrant(local=False)
    embedder = init_embedder()
    print("Initialization complete.")