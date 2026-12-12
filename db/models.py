"""
SQLAlchemy models — single source of truth for all persistent data.

Tables:
    events          — Polymarket events (from Gamma API)
    markets         — Polymarket markets (from Gamma API)  
    tags            — Event tags (normalized)
    event_tags      — M2M: events <-> tags
    market_snapshots — Price/volume time-series (every 5 min)
    news            — All collected news articles
    predictions     — LLM analysis results
    agents          — Agent configs for A/B testing
    trades          — Executed trade log
"""

import json
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ──────────────────────────── M2M ────────────────────────────

event_tags = Table(
    "event_tags",
    Base.metadata,
    Column("event_id", Integer, ForeignKey("events.id"), primary_key=True),
    Column("tag_id", String, ForeignKey("tags.id"), primary_key=True),
)


# ──────────────────────────── Tags ────────────────────────────

class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    label: Mapped[str | None] = mapped_column(String, nullable=True)
    slug: Mapped[str | None] = mapped_column(String, nullable=True)

    events: Mapped[list["Event"]] = relationship(
        secondary=event_tags, back_populates="tags"
    )


# ──────────────────────────── Events ────────────────────────────

class Event(Base):
    __tablename__ = "events"

    # Identity — from Polymarket API
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ticker: Mapped[str | None] = mapped_column(String, nullable=True)
    slug: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    image: Mapped[str | None] = mapped_column(String, nullable=True)
    icon: Mapped[str | None] = mapped_column(String, nullable=True)

    # Dates
    start_date: Mapped[str | None] = mapped_column(String, nullable=True)
    end_date: Mapped[str | None] = mapped_column(String, nullable=True)
    creation_date: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)

    # Status flags
    active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    closed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    archived: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    featured: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    restricted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    new: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    enable_order_book: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Metrics
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume_24hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity_clob: Mapped[float | None] = mapped_column(Float, nullable=True)
    competitive: Mapped[float | None] = mapped_column(Float, nullable=True)
    comment_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String, nullable=True)

    # Cached embedding (768-dim float32 → bytes)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    # Internal tracking
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    tags: Mapped[list[Tag]] = relationship(
        secondary=event_tags, back_populates="events", lazy="selectin"
    )
    markets: Mapped[list["Market"]] = relationship(back_populates="event")


# ──────────────────────────── Markets ────────────────────────────

class Market(Base):
    __tablename__ = "markets"

    # Identity
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    event_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("events.id"), nullable=True, index=True
    )
    question: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    slug: Mapped[str | None] = mapped_column(String, nullable=True)
    condition_id: Mapped[str | None] = mapped_column(String, nullable=True)
    question_id: Mapped[str | None] = mapped_column(String, nullable=True)
    image: Mapped[str | None] = mapped_column(String, nullable=True)
    icon: Mapped[str | None] = mapped_column(String, nullable=True)
    group_item_title: Mapped[str | None] = mapped_column(String, nullable=True)

    # Outcomes stored as JSON strings — parsed on read
    # e.g. '["Yes","No"]', '[0.45, 0.55]', '["token_id_1","token_id_2"]'
    outcomes: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome_prices: Mapped[str | None] = mapped_column(Text, nullable=True)
    clob_token_ids: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Dates
    start_date: Mapped[str | None] = mapped_column(String, nullable=True)
    end_date: Mapped[str | None] = mapped_column(String, nullable=True)
    deployed_timestamp: Mapped[str | None] = mapped_column(String, nullable=True)
    accepting_orders_timestamp: Mapped[str | None] = mapped_column(
        String, nullable=True
    )
    created_at: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String, nullable=True)

    # Status
    active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    closed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    archived: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    accepting_orders: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    neg_risk: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    enable_order_book: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    funded: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    deployed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Resolution
    resolution_source: Mapped[str | None] = mapped_column(String, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    review_status: Mapped[str | None] = mapped_column(String, nullable=True)

    # Metrics
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    spread: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume_24hr: Mapped[float | None] = mapped_column(Float, nullable=True)
    volume_clob: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity_clob: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Rewards (JSON blob — changes rarely, only needed for trading)
    clob_rewards_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    rewards_min_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    rewards_max_spread: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Order config
    order_min_size: Mapped[float | None] = mapped_column(Float, nullable=True)
    order_price_min_tick_size: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )

    # Cached embedding
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    # Internal tracking
    synced_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    event: Mapped[Event | None] = relationship(back_populates="markets")
    snapshots: Mapped[list["MarketSnapshot"]] = relationship(back_populates="market")

    # Helpers for JSON fields
    def get_outcomes(self) -> list:
        return json.loads(self.outcomes) if self.outcomes else []

    def get_outcome_prices(self) -> list[float]:
        raw = json.loads(self.outcome_prices) if self.outcome_prices else []
        return [float(p) for p in raw]

    def get_clob_token_ids(self) -> list[str]:
        return json.loads(self.clob_token_ids) if self.clob_token_ids else []


# ──────────────────────── Market Snapshots ────────────────────────

class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("markets.id"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    # Snapshot data
    outcome_prices: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    spread: Mapped[float | None] = mapped_column(Float, nullable=True)

    market: Mapped[Market] = relationship(back_populates="snapshots")

    __table_args__ = (
        Index("ix_snapshots_market_time", "market_id", "timestamp"),
    )

    def get_outcome_prices(self) -> list[float]:
        raw = json.loads(self.outcome_prices) if self.outcome_prices else []
        return [float(p) for p in raw]


# ──────────────────────────── News ────────────────────────────

class News(Base):
    __tablename__ = "news"

    id: Mapped[str] = mapped_column(String, primary_key=True)  # UUID5
    text: Mapped[str] = mapped_column(Text, nullable=False)
    full_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String, nullable=True)
    source: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)

    published_at: Mapped[str | None] = mapped_column(String, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    # Replaces Redis queue: LLM processor polls for unprocessed news
    processed: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    # Cached embedding
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    # Relationships
    predictions: Mapped[list["Prediction"]] = relationship(back_populates="news")

    __table_args__ = (
        Index("ix_news_processed_collected", "processed", "collected_at"),
    )


# ──────────────────────────── Agents ────────────────────────────

class Agent(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    model: Mapped[str | None] = mapped_column(String, nullable=True)
    prompt_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    config_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    predictions: Mapped[list["Prediction"]] = relationship(back_populates="agent")
    trades: Mapped[list["TradeLog"]] = relationship(back_populates="agent")

    __table_args__ = (
        UniqueConstraint("name", "prompt_hash", name="uq_agent_version"),
    )


# ──────────────────────── Predictions ────────────────────────

class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    news_id: Mapped[str] = mapped_column(
        String, ForeignKey("news.id"), nullable=False, index=True
    )
    event_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("events.id"), nullable=True
    )
    market_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("markets.id"), nullable=True
    )
    agent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agents.id"), nullable=True
    )

    # PricePrediction fields
    direction: Mapped[str] = mapped_column(String, nullable=False)  # up/down/no_change
    confidence: Mapped[int] = mapped_column(Integer, nullable=False)
    magnitude: Mapped[str] = mapped_column(String, nullable=False)  # weak/moderate/strong

    # Context for reproducibility
    context_news_ids: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list of news IDs used
    prompt_version: Mapped[str | None] = mapped_column(String, nullable=True)

    # Snapshot of market state at prediction time
    outcome_prices_at_prediction: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )

    # Relationships
    news: Mapped[News] = relationship(back_populates="predictions")
    event: Mapped[Event | None] = relationship()
    market: Mapped[Market | None] = relationship()
    agent: Mapped[Agent | None] = relationship(back_populates="predictions")

    __table_args__ = (
        Index("ix_predictions_agent_created", "agent_id", "created_at"),
    )


# ──────────────────────── Trade Log ────────────────────────

class TradeLog(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prediction_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("predictions.id"), nullable=True
    )
    market_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("markets.id"), nullable=True
    )
    agent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agents.id"), nullable=True
    )

    # Trade details
    asset_id: Mapped[str | None] = mapped_column(String, nullable=True)
    side: Mapped[str] = mapped_column(String, nullable=False)  # BUY/SELL
    size: Mapped[float] = mapped_column(Float, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False)

    # Execution
    status: Mapped[str | None] = mapped_column(String, nullable=True)
    transaction_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # PnL (filled after market resolution)
    pnl: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Relationships
    prediction: Mapped[Prediction | None] = relationship()
    market: Mapped[Market | None] = relationship()
    agent: Mapped[Agent | None] = relationship(back_populates="trades")
