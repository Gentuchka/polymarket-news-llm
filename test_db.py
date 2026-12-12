"""Quick smoke test for db layer."""
from db.database import init_db, get_session
from db.converters import (
    api_event_to_db,
    api_market_to_db,
    news_dict_to_db,
    market_to_snapshot,
    extract_tags_from_api_event,
    embedding_from_bytes,
)
from db.models import Event, Market, News, MarketSnapshot, Tag

init_db()
print("1. DB created OK")

# Test event converter
ev = api_event_to_db(
    {"id": "123", "title": "Test Event", "slug": "test", "active": True, "volume": 50000.0},
    embedding=[0.1] * 768,
)
assert ev.id == 123
assert ev.title == "Test Event"
restored = embedding_from_bytes(ev.embedding)
assert len(restored) == 768
print("2. Event converter OK")

# Test market converter
mk = api_market_to_db(
    {
        "id": 456,
        "question": "Will X happen?",
        "outcomePrices": '["0.45","0.55"]',
        "clobTokenIds": '["t1","t2"]',
        "outcome": ["Yes", "No"],
    },
    event_id=123,
)
assert mk.id == 456
assert mk.get_outcome_prices() == [0.45, 0.55]
assert mk.get_clob_token_ids() == ["t1", "t2"]
print("3. Market converter OK")

# Test snapshot
snap = market_to_snapshot({"id": 456, "outcomePrices": [0.45, 0.55], "volume": 1000})
assert snap.market_id == 456
print("4. Snapshot converter OK")

# Test news converter
nw = news_dict_to_db({"news_id": "abc-123", "text": "Breaking news", "source": "rss"})
assert nw.id == "abc-123"
assert nw.processed == False
print("5. News converter OK")

# Test tag extraction
tags = extract_tags_from_api_event(
    {"id": 1, "tags": [{"id": "pol", "label": "Politics"}, {"id": "crypto", "label": "Crypto"}]}
)
assert len(tags) == 2
print("6. Tag extraction OK")

# Test actual DB write/read roundtrip
session = get_session()
try:
    session.merge(ev)
    session.commit()

    loaded = session.get(Event, 123)
    assert loaded.title == "Test Event"
    assert loaded.active == True

    # Clean up test data
    session.delete(loaded)
    session.commit()
    print("7. DB write/read roundtrip OK")
finally:
    session.close()

print("\nAll tests passed!")
