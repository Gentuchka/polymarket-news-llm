from langgraph.graph import StateGraph
from langgraph.types import Command
from langgraph.graph import StateGraph, START

from langchain_community.vectorstores import FAISS, Qdrant
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.retrievers import BM25Retriever
from langchain.retrievers import EnsembleRetriever

from typing import TypedDict, List, Annotated, Tuple, Literal

import json

from .. utils.structure import PricePrediction, News, Event
from ..utils.initializer import init_embedder, init_qdrant, init_redis 

from llm_module.llm_experimental import NewsLLM


class State(TypedDict):
    raw_news: News
    processing_news: Tuple[News, List[Event]]
    processed_news: Tuple[News, Event, PricePrediction]

# ---- Config ----
EMBED_MODEL = 'sentence-transformers/all-mpnet-base-v2'  # good balance speed/quality
bm25_k = 50  # candidates from BM25
hybrid_weights = [0.4, 0.6]  # BM25 / Embedding weight
DEBUG = True

embeddings = HuggingFaceEmbeddings(model_name=EMBED_MODEL)

qdrant_events = Qdrant(
    client=init_qdrant(),
    collection_name="events",
    embeddings=embeddings
)

qdrant_news_archive = Qdrant(
    client=init_qdrant(),
    collection_name="news_archive",
    embeddings=embeddings,
)


news_retriever = qdrant_news_archive.as_retriever(search_kwargs={"k": 20})
events_retriever = qdrant_events.as_retriever(search_kwargs={"k": bm25_k})

# ---- Create BM25 retriever for EVENTS ----
bm25_event_retriever = BM25Retriever.from_texts(
    texts=[f"{e['title']} {e['description']} {' '.join(e['tags'])}" for e in events],
    metadatas=events
)
bm25_event_retriever.k = bm25_k


# ---- Hybrid retriever for EVENTS ----
hybrid_event_retriever = EnsembleRetriever(
    retrievers=[bm25_event_retriever, events_retriever],
    weights=hybrid_weights
)



class Llm_processor:
    def __init__(self, r, events_retriever: EnsembleRetriever, news_retriever, embedder):
        self.events_retriever = events_retriever
        self.news_retriever = news_retriever
        self.r = r
        self.embedder = embedder
        self.llm = NewsLLM()

    def find_relevant_event_for_news(self, news: News):
        full_text = news.full_text
        text = news.text
        if full_text != '':
            text = ("Title: " + text + "\nNews: " + full_text[:500])

        results = self.events_retriever.get_relevant_documents(text)

        return results  # list of Document with metadata = event dict

    def find_context_for_event(self, event: Event):
        # Use event description + tags as query
        query = f"{event.title} {event.description} {' '.join(event.tags)}"
        results = self.news_retriever.get_relevant_documents(query)
        return results

    def process_news(self, raw_news: News):
        event_docs = self.find_relevant_event_for_news(raw_news)
        pass

    def send_news_to_redis(self, raw_news: News, event: Event, pp: PricePrediction):
        pass

    def main_loop(self):
        pass

