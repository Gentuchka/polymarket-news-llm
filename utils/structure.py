import time
from datetime import datetime
from typing import List, Literal, Dict
from pydantic import BaseModel, ValidationError, field_validator
from pydantic_core.core_schema import FieldValidationInfo
import uuid

class PricePrediction(BaseModel):
    direction: Literal["up", "down", "no_change"]
    confidence: int
    magnitude: Literal["weak", "moderate", "strong"]


class News(BaseModel):
    id: str
    text: str
    link: str
    date: str
    full_text: str
    source: str

    @field_validator('id')
    def news_must_be_uuid(cls, id, info: FieldValidationInfo):

        if 'news_id' in info.data and id != str(uuid.uuid5(uuid.NAMESPACE_DNS, info.data['text'])):
            raise ValueError('news_id is incorrect!')
        return id
    

class Event(BaseModel):
    id: int
    title: str
    tags: List[str]
    ticker: str
    slug: str   
    volume: float
    liquidity: float
    creationDate: str
    endDate: str
    market_type: str
    image: str
    description: str
    time_added: str  # ISO format datetime string
    outcomes: List[Dict]
    outcomePrices: List[float]
    oneDayPriceChange: float
    oneWeekPriceChange: float
    oneMonthPriceChange: float

    def to_qdrant_payload(self, embedder) -> dict:
        text_tags = " ".join(self.tags)
        text_to_embed = self.title + text_tags

        return {
            "id": self.id,
            "vector": embedder.encode(text_to_embed).tolist(),
            "payload": {
                "title": self.title,
                "tags": self.tags,
                "ticker": self.ticker,
                "slug": self.slug,
                "volume": self.volume,
                "liquidity": self.liquidity,
                "creationDate": self.creationDate,
                "endDate": self.endDate,
                "market_type": self.market_type,
                "image": self.image,
                "description": self.description,
                "time_added": datetime.fromtimestamp(time.time()),
                "outcomes": self.outcomes,
                "outcomePrices": self.outcomePrices,
                "oneDayPriceChange": self.oneDayPriceChange,
                "oneWeekPriceChange": self.oneWeekPriceChange,
                "oneMonthPriceChange": self.oneMonthPriceChange,
            }
        }