"""
LLM Processor — reads unprocessed news from SQLite, classifies against events,
generates predictions via DeepSeek, writes results to predictions table.

Replaces Redis-based Llm_processor.
"""

import hashlib
import json
import logging
import time

import numpy as np
from sqlalchemy import select, update

from config import settings
from db.database import get_session
from db.models import Event, Market, News, Prediction, Agent

logger = logging.getLogger(__name__)


class LlmProcessorSQL:
    """Polls SQLite for unprocessed news, runs LLM analysis, writes predictions."""

    def __init__(self, qdrant_client, embedder):
        self.q = qdrant_client
        self.embedder = embedder

        from llm_module.llm import Llm
        self.model = Llm(settings.llm.deepseek_token, debug=False)
        logger.info("LLM initialized (DeepSeek)")

        # Register or fetch agent record for A/B tracking
        self.agent_id = self._ensure_agent()

    def _ensure_agent(self) -> int:
        """Create or fetch the agent row for this configuration."""
        from llm_module.llm import SYSTEM_PROMPT

        prompt_hash = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:16]
        session = get_session()
        try:
            agent = session.execute(
                select(Agent).where(
                    Agent.name == "deepseek_v1",
                    Agent.prompt_hash == prompt_hash,
                )
            ).scalar_one_or_none()

            if agent is None:
                agent = Agent(
                    name="deepseek_v1",
                    model="deepseek-chat",
                    prompt_hash=prompt_hash,
                    config_json=json.dumps({"embedding_model": settings.llm.embedding_model}),
                )
                session.add(agent)
                session.commit()
                logger.info(f"Registered agent id={agent.id}")
            return agent.id
        finally:
            session.close()

    # ──────────────── News polling ────────────────

    def _fetch_unprocessed(self, limit: int = 10) -> list[News]:
        session = get_session()
        try:
            rows = session.execute(
                select(News)
                .where(News.processed == False)
                .order_by(News.collected_at)
                .limit(limit)
            ).scalars().all()
            # Detach from session so we can use them after close
            for r in rows:
                session.expunge(r)
            return rows
        finally:
            session.close()

    def _mark_processed(self, news_id: str):
        session = get_session()
        try:
            session.execute(
                update(News).where(News.id == news_id).values(processed=True)
            )
            session.commit()
        finally:
            session.close()

    # ──────────────── Event classification (Qdrant RAG) ────────────────

    def classify_event(self, vector: list[float], top_k: int = 3) -> list:
        """Find closest events in Qdrant by embedding similarity."""
        results = self.q.search(
            collection_name=settings.qdrant.events_collection,
            query_vector=vector,
            limit=top_k,
        )
        return [res.id for res in results]

    def get_context_from_event(self, event_id, threshold: float = 0.7) -> list:
        """Get related news IDs from Qdrant news archive."""
        event_point = self.q.retrieve(
            collection_name=settings.qdrant.events_collection,
            ids=[event_id],
            with_vectors=True,
        )
        if not event_point:
            return []
        query_vector = event_point[0].vector
        hits = self.q.search(
            collection_name=settings.qdrant.news_collection,
            query_vector=query_vector,
            limit=5,
            score_threshold=threshold,
        )
        return [hit.id for hit in hits]

    def get_context(self, event_info, threshold: float = 0.7) -> tuple[str, list]:
        """Build context string from Qdrant news archive.
        
        Returns (context_text, context_news_ids).
        """
        if "top_news" in event_info.payload:
            context_ids = event_info.payload["top_news"]
        else:
            context_ids = self.get_context_from_event(event_info.id, threshold)

        if not context_ids:
            return "", []

        points = self.q.retrieve(
            collection_name=settings.qdrant.news_collection,
            ids=context_ids,
            with_vectors=False,
            with_payload=True,
        )
        context = " ".join(
            p.payload["text"] for p in points if "text" in p.payload
        )
        return context, context_ids

    # ──────────────── Event info from SQL ────────────────

    def _get_event_from_db(self, event_id: int) -> Event | None:
        session = get_session()
        try:
            return session.get(Event, event_id)
        finally:
            session.close()

    def _get_first_market_for_event(self, event_id: int) -> Market | None:
        session = get_session()
        try:
            return session.execute(
                select(Market).where(Market.event_id == event_id).limit(1)
            ).scalar_one_or_none()
        finally:
            session.close()

    # ──────────────── Process single news ────────────────

    def process_news(self, news: News, threshold: float = 0.7):
        """Classify news against events, run LLM, write predictions."""
        text = news.text
        if news.full_text:
            text = f"Title: {text}\nNews: {news.full_text[:500]}"

        # Compute embedding
        if news.embedding:
            vector = np.frombuffer(news.embedding, dtype=np.float32).tolist()
        else:
            vector = self.embedder.encode(text).tolist()

        event_ids = self.classify_event(vector)

        for event_id in event_ids:
            try:
                # Get event info from Qdrant (needed for cached top_news)
                event_points = self.q.retrieve(
                    collection_name=settings.qdrant.events_collection,
                    ids=[event_id],
                    with_payload=True,
                )
                if not event_points:
                    continue
                event_info = event_points[0]

                context, context_ids = self.get_context(event_info, threshold)

                # Parse outcome prices
                raw_prices = event_info.payload.get("outcomePrices", "[]")
                outcome_prices = raw_prices.strip("[]").split(",")
                outcome_prices = [
                    float(p.strip().strip('"').strip("'")) for p in outcome_prices if p.strip()
                ]

                outcomes = event_info.payload.get("outcomes", [])
                question = event_info.payload.get("title", "")

                # Run LLM
                prediction = self.model.analyze_news(
                    text, context, question, outcome_prices, outcomes
                )

                # Find matching market in SQL for FK
                market = self._get_first_market_for_event(event_id)

                # Build link
                ticker = event_info.payload.get("ticker") or event_info.payload.get("slug", "")
                link = f"https://polymarket.com/event/{ticker}"

                # Save prediction to SQL
                session = get_session()
                try:
                    pred = Prediction(
                        news_id=news.id,
                        event_id=event_id,
                        market_id=market.id if market else None,
                        agent_id=self.agent_id,
                        direction=prediction.direction,
                        confidence=prediction.confidence,
                        magnitude=prediction.magnitude,
                        context_news_ids=json.dumps(context_ids),
                        prompt_version="v1",
                        outcome_prices_at_prediction=json.dumps(outcome_prices),
                    )
                    session.add(pred)
                    session.commit()
                    logger.info(
                        f"Prediction saved: news={news.id[:8]}.. event={event_id} "
                        f"→ {prediction.direction} conf={prediction.confidence}"
                    )
                finally:
                    session.close()

                # Also upsert to Qdrant archive
                try:
                    from qdrant_client.models import PointStruct
                    self.q.upsert(
                        collection_name=settings.qdrant.news_collection,
                        points=[PointStruct(
                            id=news.id,
                            vector=vector,
                            payload={
                                "text": text,
                                "event_id": event_id,
                                "prediction": {
                                    "direction": prediction.direction,
                                    "confidence": prediction.confidence,
                                    "magnitude": prediction.magnitude,
                                },
                            },
                        )],
                    )
                except Exception as e:
                    logger.warning(f"Qdrant upsert failed (non-critical): {e}")

            except Exception as e:
                logger.error(f"Error processing event {event_id}: {e}", exc_info=True)

    # ──────────────── Main loop ────────────────

    def process_news_loop(self, threshold: float = 0.7, poll_interval: int = 5):
        """Poll SQLite for unprocessed news, process each, mark done."""
        logger.info("Starting SQL-based news processing loop")
        while True:
            news_batch = self._fetch_unprocessed(limit=10)
            if not news_batch:
                time.sleep(poll_interval)
                continue

            for news in news_batch:
                try:
                    logger.info(f"Processing: {news.text[:60]}...")
                    self.process_news(news, threshold)
                except Exception as e:
                    logger.error(f"Failed processing news {news.id}: {e}", exc_info=True)
                finally:
                    self._mark_processed(news.id)

                time.sleep(poll_interval)
