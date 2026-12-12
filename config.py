import os
from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


class DatabaseSettings(BaseSettings):
    url: str = Field(
        default=f"sqlite:///{BASE_DIR / 'data' / 'polymarket.db'}",
        alias="DATABASE_URL",
    )
    echo: bool = False


class QdrantSettings(BaseSettings):
    url: Optional[str] = Field(default=None, alias="QDRANT_URL")
    api_key: Optional[str] = Field(default=None, alias="QDRANT_API_KEY")
    local_host: str = "localhost"
    local_port: int = 6333
    events_collection: str = "events"
    news_collection: str = "news_archive"


class TelegramSettings(BaseSettings):
    bot_token: Optional[str] = Field(default=None, alias="TELEGRAM_TOKEN")
    api_id: Optional[str] = Field(default=None, alias="TELEGRAM_API_ID")
    api_hash: Optional[str] = Field(default=None, alias="TELEGRAM_API_HASH")


class LLMSettings(BaseSettings):
    deepseek_token: Optional[str] = Field(default=None, alias="DEEPSEEK_API_TOKEN")
    openai_key: Optional[str] = Field(default=None, alias="OPENAI_API_KEY")
    embedding_model: str = "all-mpnet-base-v2"
    embedding_dim: int = 768


class PolymarketAPISettings(BaseSettings):
    gamma_url: str = "https://gamma-api.polymarket.com"
    clob_api_key: Optional[str] = Field(default=None, alias="CLOB_API_KEY")
    clob_secret: Optional[str] = Field(default=None, alias="CLOB_SECRET")
    clob_passphrase: Optional[str] = Field(default=None, alias="CLOB_PASS_PHRASE")
    wallet_private_key: Optional[str] = Field(
        default=None, alias="POLYGON_WALLET_PRIVATE_KEY"
    )


class PolymarketFilterSettings(BaseSettings):
    min_volume: float = 10000
    categories_include: List[str] = [
        "politics",
        "crypto",
        "world",
        "science",
        "elections",
    ]
    keywords_include: List[str] = [
        "trump",
        "biden",
        "musk",
        "ukraine",
        "russia",
        "israel",
        "election",
        "president",
        "senate",
        "congress",
        "republican",
        "democrat",
        "bitcoin",
        "ethereum",
        "openai",
    ]
    keywords_exclude: List[str] = []


class ParserSettings(BaseSettings):
    timeout: int = Field(default=10, alias="PARSER_TIMEOUT")
    rss_freshness_minutes: int = 5
    telegram_rate_limit: int = 20  # messages per minute
    tgstat_channel_url: Optional[str] = Field(default=None, alias="CHANNEL_URL")
    rss_feeds: List[str] = [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
    ]


class SnapshotSettings(BaseSettings):
    interval_seconds: int = 300  # 5 minutes
    batch_size: int = 500


class Settings(BaseSettings):
    db: DatabaseSettings = DatabaseSettings()
    qdrant: QdrantSettings = QdrantSettings()
    telegram: TelegramSettings = TelegramSettings()
    llm: LLMSettings = LLMSettings()
    polymarket_api: PolymarketAPISettings = PolymarketAPISettings()
    polymarket_filters: PolymarketFilterSettings = PolymarketFilterSettings()
    parser: ParserSettings = ParserSettings()
    snapshots: SnapshotSettings = SnapshotSettings()

    is_local: bool = Field(default=False, alias="IS_LOCAL")


settings = Settings()
