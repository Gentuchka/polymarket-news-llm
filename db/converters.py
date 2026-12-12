"""
Converters between Pydantic API schemas (objects.py) and SQLAlchemy DB models.

Usage:
    from agents.application.objects import PolymarketEvent as APIEvent, Market as APIMarket
    from db.converters import api_event_to_db, api_market_to_db, news_dict_to_db

    db_event = api_event_to_db(api_event)
    db_market = api_market_to_db(api_market, event_id=123)
    db_news = news_dict_to_db(raw_news_dict)
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

import numpy as np

from db.models import Event, Market, MarketSnapshot, News, Tag


# ──────────────────────── Helpers ────────────────────────


def _safe_json_dumps(value) -> Optional[str]:
    """Convert list/dict to JSON string, handling already-stringified API fields."""
    if value is None:
        return None
    if isinstance(value, str):
        # Already a JSON string from API (e.g. '["Yes","No"]')
        try:
            json.loads(value)
            return value
        except (json.JSONDecodeError, TypeError):
            return json.dumps(value)
    return json.dumps(value)


def _embedding_to_bytes(embedding) -> Optional[bytes]:
    """Convert embedding (list[float] or np.ndarray) to bytes for BLOB storage."""
    if embedding is None:
        return None
    if isinstance(embedding, bytes):
        return embedding
    arr = np.array(embedding, dtype=np.float32)
    return arr.tobytes()


def embedding_from_bytes(blob: Optional[bytes], dim: int = 768) -> Optional[list[float]]:
    """Reconstruct embedding list from BLOB. Used when loading into Qdrant."""
    if blob is None:
        return None
    arr = np.frombuffer(blob, dtype=np.float32)
    return arr.tolist()


# ──────────────────── PolymarketEvent → db.Event ────────────────────


def api_event_to_db(
    api_event,  # PolymarketEvent from objects.py or raw dict from Gamma API
    embedding: Optional[list[float]] = None,
) -> Event:
    """Convert a Polymarket API event (Pydantic model or dict) to a DB Event."""

    if hasattr(api_event, "model_dump"):
        d = api_event.model_dump()
    elif isinstance(api_event, dict):
        d = api_event
    else:
        raise TypeError(f"Expected dict or Pydantic model, got {type(api_event)}")

    return Event(
        id=int(d["id"]),
        ticker=d.get("ticker"),
        slug=d.get("slug"),
        title=d.get("title"),
        description=d.get("description"),
        image=d.get("image"),
        icon=d.get("icon"),
        start_date=d.get("startDate"),
        end_date=d.get("endDate"),
        creation_date=d.get("creationDate"),
        created_at=d.get("createdAt"),
        updated_at=d.get("updatedAt"),
        active=d.get("active"),
        closed=d.get("closed"),
        archived=d.get("archived"),
        featured=d.get("featured"),
        restricted=d.get("restricted"),
        new=d.get("new"),
        enable_order_book=d.get("enableOrderBook"),
        volume=d.get("volume"),
        liquidity=d.get("liquidity"),
        volume_24hr=d.get("volume24hr"),
        liquidity_clob=d.get("liquidityClob"),
        competitive=d.get("competitive"),
        comment_count=d.get("commentCount"),
        review_status=d.get("reviewStatus"),
        embedding=_embedding_to_bytes(embedding),
        synced_at=datetime.now(timezone.utc),
    )


def extract_tags_from_api_event(api_event) -> list[Tag]:
    """Extract Tag DB objects from API event's tags field."""
    if hasattr(api_event, "model_dump"):
        d = api_event.model_dump()
    elif isinstance(api_event, dict):
        d = api_event
    else:
        return []

    raw_tags = d.get("tags") or []
    tags = []
    for t in raw_tags:
        if isinstance(t, dict):
            tags.append(Tag(id=str(t["id"]), label=t.get("label"), slug=t.get("slug")))
        elif isinstance(t, str):
            tags.append(Tag(id=t, label=t, slug=None))
    return tags


# ──────────────────── Market → db.Market ────────────────────


def api_market_to_db(
    api_market,  # Market from objects.py or raw dict from Gamma API
    event_id: Optional[int] = None,
    embedding: Optional[list[float]] = None,
) -> Market:
    """Convert a Polymarket API market (Pydantic model or dict) to a DB Market."""

    if hasattr(api_market, "model_dump"):
        d = api_market.model_dump()
    elif isinstance(api_market, dict):
        d = api_market
    else:
        raise TypeError(f"Expected dict or Pydantic model, got {type(api_market)}")

    # Resolve event_id: explicit param > nested event > None
    if event_id is None:
        events = d.get("events") or []
        if events and isinstance(events[0], dict):
            event_id = int(events[0]["id"])

    # ClobRewards as JSON blob
    clob_rewards = d.get("clobRewards")
    clob_rewards_json = None
    if clob_rewards:
        if isinstance(clob_rewards[0], dict):
            clob_rewards_json = json.dumps(clob_rewards)
        else:
            clob_rewards_json = json.dumps(
                [r.model_dump() if hasattr(r, "model_dump") else r for r in clob_rewards]
            )

    return Market(
        id=int(d["id"]),
        event_id=event_id,
        question=d.get("question"),
        description=d.get("description"),
        slug=d.get("slug"),
        condition_id=d.get("conditionId"),
        question_id=d.get("questionID"),
        image=d.get("image"),
        icon=d.get("icon"),
        group_item_title=d.get("groupItemTitle"),
        outcomes=_safe_json_dumps(d.get("outcome") or d.get("outcomes")),
        outcome_prices=_safe_json_dumps(d.get("outcomePrices")),
        clob_token_ids=_safe_json_dumps(d.get("clobTokenIds")),
        start_date=d.get("startDate") or d.get("startDateIso"),
        end_date=d.get("endDate") or d.get("endDateIso"),
        deployed_timestamp=d.get("deployedTimestamp"),
        accepting_orders_timestamp=d.get("acceptingOrdersTimestamp"),
        created_at=d.get("createdAt"),
        updated_at=d.get("updatedAt"),
        active=d.get("active"),
        closed=d.get("closed"),
        archived=d.get("archived"),
        accepting_orders=d.get("acceptingOrders"),
        neg_risk=d.get("negRisk"),
        enable_order_book=d.get("enableOrderBook"),
        funded=d.get("funded"),
        deployed=d.get("deployed"),
        resolution_source=d.get("resolutionSource"),
        resolved_by=d.get("resolvedBy"),
        review_status=d.get("reviewStatus"),
        volume=d.get("volume"),
        liquidity=d.get("liquidity"),
        spread=d.get("spread"),
        volume_24hr=d.get("volume24hr"),
        volume_clob=d.get("volumeClob"),
        liquidity_clob=d.get("liquidityClob"),
        clob_rewards_json=clob_rewards_json,
        rewards_min_size=d.get("rewardsMinSize"),
        rewards_max_spread=d.get("rewardsMaxSpread"),
        order_min_size=d.get("orderMinSize"),
        order_price_min_tick_size=d.get("orderPriceMinTickSize"),
        embedding=_embedding_to_bytes(embedding),
        synced_at=datetime.now(timezone.utc),
    )


# ──────────────────── Market → db.MarketSnapshot ────────────────────


def market_to_snapshot(api_market) -> MarketSnapshot:
    """Create a price snapshot from a market API response or dict."""
    if hasattr(api_market, "model_dump"):
        d = api_market.model_dump()
    elif isinstance(api_market, dict):
        d = api_market
    else:
        raise TypeError(f"Expected dict or Pydantic model, got {type(api_market)}")

    return MarketSnapshot(
        market_id=int(d["id"]),
        timestamp=datetime.now(timezone.utc),
        outcome_prices=_safe_json_dumps(d.get("outcomePrices")),
        volume=d.get("volume"),
        liquidity=d.get("liquidity"),
        spread=d.get("spread"),
    )


# ──────────────────── News dict → db.News ────────────────────


def news_dict_to_db(
    raw: dict,
    embedding: Optional[list[float]] = None,
) -> News:
    """Convert a raw news dict (from parsers) to a DB News object.

    Expected keys: news_id, text, full_text, link, date, source, views
    """
    news_id = str(raw.get("news_id") or raw.get("id", ""))
    if not news_id:
        news_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, raw.get("text", "")))

    return News(
        id=news_id,
        text=raw.get("text", ""),
        full_text=raw.get("full_text"),
        link=raw.get("link"),
        source=raw.get("source"),
        views=raw.get("views"),
        published_at=raw.get("date"),
        collected_at=datetime.now(timezone.utc),
        processed=False,
        embedding=_embedding_to_bytes(embedding),
    )
