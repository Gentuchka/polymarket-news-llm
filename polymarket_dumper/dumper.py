"""
Polymarket Dumper — syncs events, markets, and takes price snapshots.

Fetches all data from Gamma API and writes to SQLite.
Configurable filters control which events/markets are stored.
Price snapshots are taken at a configurable interval (default: 5 min).
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import requests
from sqlalchemy.orm import Session

from config import settings
from db.converters import api_event_to_db, api_market_to_db, extract_tags_from_api_event
from db.database import get_session
from db.models import Event, Market, MarketSnapshot, Tag

logger = logging.getLogger(__name__)

GAMMA_URL = settings.polymarket_api.gamma_url


# ──────────────────────── API Fetching ────────────────────────


def fetch_all_events(delay: float = 0.1) -> list[dict]:
    """Fetch all active events from Gamma API with pagination."""
    url = f"{GAMMA_URL}/events"
    limit = 500
    offset = 0
    all_events = []

    while True:
        try:
            resp = requests.get(
                url, params={"closed": "false", "limit": limit, "offset": offset}, timeout=30
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            logger.error(f"Failed to fetch events at offset {offset}: {e}")
            break

        if not data:
            break

        all_events.extend(data)
        logger.debug(f"Fetched {len(data)} events (total: {len(all_events)})")
        offset += limit
        time.sleep(delay)

    return all_events


def fetch_all_markets(delay: float = 0.1) -> list[dict]:
    """Fetch all active markets from Gamma API with pagination."""
    url = f"{GAMMA_URL}/markets"
    limit = 500
    offset = 0
    all_markets = []

    while True:
        try:
            resp = requests.get(
                url, params={"closed": "false", "limit": limit, "offset": offset}, timeout=30
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            logger.error(f"Failed to fetch markets at offset {offset}: {e}")
            break

        if not data:
            break

        all_markets.extend(data)
        logger.debug(f"Fetched {len(data)} markets (total: {len(all_markets)})")
        offset += limit
        time.sleep(delay)

    return all_markets


# ──────────────────────── Filtering ────────────────────────


def passes_filters(event: dict) -> bool:
    """Check if an event passes the configured filters."""
    filters = settings.polymarket_filters

    # Volume check
    volume = event.get("volume") or 0
    if volume < filters.min_volume:
        return False

    # Keyword check
    title = (event.get("title") or "").lower()
    description = (event.get("description") or "").lower()
    combined = f"{title} {description}"

    # Exclude keywords
    for kw in filters.keywords_exclude:
        if kw.lower() in combined:
            return False

    # Include keywords (at least one must match)
    if filters.keywords_include:
        if not any(kw.lower() in combined for kw in filters.keywords_include):
            return False

    return True


# ──────────────────────── Sync Logic ────────────────────────


def sync_events(embedder=None) -> int:
    """
    Fetch events from API and upsert into SQLite.
    Returns count of new/updated events.
    """
    raw_events = fetch_all_events()
    logger.info(f"Fetched {len(raw_events)} events from API")

    filtered = [e for e in raw_events if passes_filters(e)]
    logger.info(f"After filtering: {len(filtered)} events")

    session: Session = get_session()
    count = 0
    try:
        for raw in filtered:
            event_id = int(raw["id"])

            # Compute embedding if embedder provided
            embedding = None
            if embedder:
                text_to_embed = (raw.get("title") or "") + " " + " ".join(
                    t.get("label", "") if isinstance(t, dict) else str(t)
                    for t in (raw.get("tags") or [])
                )
                embedding = embedder.encode(text_to_embed).tolist()

            # Check if exists
            existing = session.get(Event, event_id)
            if existing:
                # Update mutable fields
                existing.active = raw.get("active")
                existing.closed = raw.get("closed")
                existing.archived = raw.get("archived")
                existing.volume = raw.get("volume")
                existing.liquidity = raw.get("liquidity")
                existing.volume_24hr = raw.get("volume24hr")
                existing.liquidity_clob = raw.get("liquidityClob")
                existing.review_status = raw.get("reviewStatus")
                existing.updated_at = raw.get("updatedAt")
                existing.synced_at = datetime.now(timezone.utc)
                if embedding:
                    existing.embedding = np.array(embedding, dtype=np.float32).tobytes()
            else:
                db_event = api_event_to_db(raw, embedding=embedding)
                session.add(db_event)

                # Handle tags
                for tag_obj in extract_tags_from_api_event(raw):
                    existing_tag = session.get(Tag, tag_obj.id)
                    if not existing_tag:
                        session.add(tag_obj)
                        session.flush()
                        existing_tag = tag_obj
                    if existing_tag not in db_event.tags:
                        db_event.tags.append(existing_tag)

                count += 1

        session.commit()
        logger.info(f"Synced events: {count} new, {len(filtered) - count} updated")
    except Exception as e:
        session.rollback()
        logger.error(f"Error syncing events: {e}")
    finally:
        session.close()

    return count


def sync_markets(embedder=None) -> int:
    """
    Fetch markets from API and upsert into SQLite.
    Returns count of new/updated markets.
    """
    raw_markets = fetch_all_markets()
    logger.info(f"Fetched {len(raw_markets)} markets from API")

    session: Session = get_session()
    count = 0
    try:
        for raw in raw_markets:
            market_id = int(raw["id"])

            # Resolve event_id from nested events
            event_id = None
            events = raw.get("events") or []
            if events and isinstance(events[0], dict):
                event_id = int(events[0]["id"])
                # Only store markets whose event we track
                if session.get(Event, event_id) is None:
                    continue

            embedding = None
            if embedder:
                text = (raw.get("question") or "") + " " + (raw.get("description") or "")
                embedding = embedder.encode(text).tolist()

            existing = session.get(Market, market_id)
            if existing:
                # Update mutable fields
                existing.active = raw.get("active")
                existing.closed = raw.get("closed")
                existing.outcome_prices = _safe_json(raw.get("outcomePrices"))
                existing.volume = raw.get("volume")
                existing.liquidity = raw.get("liquidity")
                existing.spread = raw.get("spread")
                existing.volume_24hr = raw.get("volume24hr")
                existing.volume_clob = raw.get("volumeClob")
                existing.liquidity_clob = raw.get("liquidityClob")
                existing.accepting_orders = raw.get("acceptingOrders")
                existing.resolved_by = raw.get("resolvedBy")
                existing.review_status = raw.get("reviewStatus")
                existing.updated_at = raw.get("updatedAt")
                existing.synced_at = datetime.now(timezone.utc)
                if embedding:
                    existing.embedding = np.array(embedding, dtype=np.float32).tobytes()
            else:
                db_market = api_market_to_db(raw, event_id=event_id, embedding=embedding)
                session.add(db_market)
                count += 1

        session.commit()
        logger.info(f"Synced markets: {count} new, {len(raw_markets) - count} skipped/updated")
    except Exception as e:
        session.rollback()
        logger.error(f"Error syncing markets: {e}")
    finally:
        session.close()

    return count


def take_snapshots() -> int:
    """
    Take price snapshots for all active markets.
    Returns count of snapshots created.
    """
    session: Session = get_session()
    count = 0
    try:
        active_markets = session.query(Market).filter(Market.active == True).all()

        now = datetime.now(timezone.utc)
        for market in active_markets:
            if market.outcome_prices:
                snap = MarketSnapshot(
                    market_id=market.id,
                    timestamp=now,
                    outcome_prices=market.outcome_prices,
                    volume=market.volume,
                    liquidity=market.liquidity,
                    spread=market.spread,
                )
                session.add(snap)
                count += 1

        session.commit()
        logger.info(f"Created {count} price snapshots")
    except Exception as e:
        session.rollback()
        logger.error(f"Error taking snapshots: {e}")
    finally:
        session.close()

    return count


# ──────────────────────── Helpers ────────────────────────


def _safe_json(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value)


# ──────────────────────── Main Loop ────────────────────────


def run_dumper(embedder=None):
    """
    Main loop: sync events/markets, then take snapshots at interval.

    Cycle:
        1. Sync events (every cycle)
        2. Sync markets (every cycle)
        3. Take price snapshots (every cycle)
        4. Sleep for snapshot_interval seconds
    """
    interval = settings.snapshots.interval_seconds
    logger.info(f"Polymarket dumper started, cycle every {interval}s")

    while True:
        try:
            sync_events(embedder=embedder)
            sync_markets(embedder=embedder)
            take_snapshots()
        except Exception as e:
            logger.error(f"Dumper cycle error: {e}")

        time.sleep(interval)
