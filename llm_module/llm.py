from openai import OpenAI
from typing import List, Literal, Dict
from pydantic import BaseModel
from openai import OpenAI
import json
import ast
import os
from datetime import datetime
from pathlib import Path


SYSTEM_PROMPT = """You are a financial forecasting assistant specialized in prediction markets like Polymarket. Key principles:

1. Polymarket Basics:
- Markets resolve to 1 (Yes/Correct) or 0 (No/Wrong)
- Prices reflect probability (0.60 = 60% chance)
- Traders profit by buying undervalued outcomes

2. Analysis Rules:
a) Relevance Check:
   - If news is unrelated to market question → "no_change"
   - If news is contradictory/implausible → "no_change" with low confidence
   - Example: "Elon died" for "Will he register a party?" is irrelevant

b) Impact Assessment:
   - Positive news for outcome → price INCREASES (direction="up")
   - Negative news for outcome → price DECREASES (direction="down")
   - Neutral/ambiguous news → "no_change"

3. Confidence Guidelines:
- 0-30%: Irrelevant/contradictory news
- 30-60%: Weak/mixed signals
- 60-80%: Clear but uncertain impact
- 80-95%: Strong, unambiguous news
- 100% (always some uncertainty)

4. Magnitude Rules:
- "weak": Minor news, small price change expected (<10%)
- "moderate": Notable news, medium impact (10-25%)
- "strong": Major news, large price swing (>25%)

5. Required Output (strict JSON):
{
  "direction": "up"|"down"|"no_change",
  "confidence": 0-100,
  "magnitude": "weak"|"moderate"|"strong"

}"""

# ------------------ Константы ------------------ #

TAGS = ["trump", "musk", "israel", "ukraine", "biden"]
DEFAULT_TAG = "general"
MAX_TOKENS_HISTORY = 6000
LOG_PATH = "log/llm_chat_history.jsonl"
STATE_DIR = Path("chat_state")  # директория для хранения истории чатов

# ------------------ Pydantic Output ------------------ #
class PricePrediction(BaseModel):
    direction: Literal["up", "down", "no_change"]
    confidence: int
    magnitude: Literal["weak", "moderate", "strong"]

# ------------------ Вспомогательные ------------------ #
def _estimate_tokens(text: str) -> int:
    return len(text) // 4  # приближённо 1 токен = 4 символа

def _ensure_log_dir():
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)

def _log_removed_messages(tag: str, removed: List[Dict]):
    if not removed:
        return
    _ensure_log_dir()
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        for msg in removed:
            json.dump({
                "timestamp": datetime.utcnow().isoformat(),
                "tag": tag,
                "role": msg["role"],
                "content": msg["content"]
            }, f)
            f.write("\n")

# ------------------ Класс LLM ------------------ #
class Llm:
    def __init__(self, api_key: str, debug: bool = False):
        self.client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
        self.debug = debug
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.chat_history: Dict[str, List[Dict]] = {}
        for tag in TAGS + [DEFAULT_TAG]:
            self.chat_history[tag] = self._load_chat(tag)

    def _select_tag(self, news_text: str) -> str:
        lowered = news_text.lower()
        for tag in TAGS:
            if tag in lowered:
                return tag
        return DEFAULT_TAG

    def _load_chat(self, tag: str) -> List[Dict]:
        path = STATE_DIR / f"{tag}.json"
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                try:
                    history = json.load(f)
                    if self.debug:
                        print(f"[DEBUG] Loaded chat history for tag '{tag}' with {len(history)} messages.")
                    return history
                except Exception as e:
                    print(f"[ERROR] Failed to load chat history for {tag}: {e}")
        return [{"role": "system", "content": SYSTEM_PROMPT}]

    def _save_chat(self, tag: str):
        path = STATE_DIR / f"{tag}.json"
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.chat_history[tag], f, ensure_ascii=False, indent=2)
            if self.debug:
                print(f"[DEBUG] Saved chat history for '{tag}' to {path}")
        except Exception as e:
            print(f"[ERROR] Failed to save chat history for {tag}: {e}")

    def _truncate_chat_if_needed(self, tag: str):
        history = self.chat_history[tag]
        total_tokens = sum(_estimate_tokens(m["content"]) for m in history)

        if total_tokens <= MAX_TOKENS_HISTORY:
            return

        if self.debug:
            print(f"[DEBUG] Truncating chat for tag '{tag}', total tokens: {total_tokens}")

        new_history = [history[0]]  # Сохраняем system prompt
        removed = []

        # Идём с конца и добавляем, пока не превышаем лимит
        for m in reversed(history[1:]):
            new_history.insert(1, m)
            total_tokens = sum(_estimate_tokens(msg["content"]) for msg in new_history)
            if total_tokens > MAX_TOKENS_HISTORY:
                removed_msg = new_history.pop(1)
                removed.append(removed_msg)
                break

        self.chat_history[tag] = new_history
        _log_removed_messages(tag, removed[::-1])  # лог в исходном порядке

    def analyze_news(self, news_text: str, context: str, market_question: str,
                     outcomePrices, outcomes: List[str]) -> PricePrediction:

        if isinstance(outcomePrices, str):
            outcomePrices = ast.literal_eval(outcomePrices)
        price1, price2 = float(outcomePrices[0]), float(outcomePrices[1])

        tag = self._select_tag(news_text)
        if self.debug:
            print(f"[DEBUG] Tag selected: {tag}")

        self._truncate_chat_if_needed(tag)

        message = {
            "role": "user",
            "content":
                f"CONTEXT:\n{context}\n\n"
                f"NEWS:\n{news_text}\n\n"
                f"MARKET QUESTION:\n{market_question}\n"
                f"CURRENT PRICES: {outcomes[0]}={price1:.3f}, {outcomes[1]}={price2:.3f}"
        }

        self.chat_history[tag].append(message)

        response = self.client.chat.completions.create(
            model="deepseek-chat",
            messages=self.chat_history[tag],
            response_format={'type': 'json_object'},
            max_tokens=50
        )

        content = response.choices[0].message.content
        if self.debug:
            print(f"[DEBUG] Raw LLM Output:\n{content}")

        try:
            parsed = json.loads(content)
            prediction = PricePrediction(**parsed)
        except Exception as e:
            print("[ERROR] Failed to parse JSON. Returning no_change.")
            prediction = PricePrediction(direction="no_change", confidence=0, magnitude="weak")

        self.chat_history[tag].append({"role": "assistant", "content": content})
        self._save_chat(tag)

        return prediction

if __name__ == "__main__":
    llm_instance = Llm(os.getenv('DEEPSEEK_API_TOKEN'), debug=True)
    result = llm_instance.analyze_news(
        news_text="Elon Musk started his party registration, July 1.",
        context="Elon Musk is the CEO of Tesla and SpaceX. His actions significantly influence the stock market.",
        market_question="Will Elon register the America Party by July 31?",
        outcomePrices="[0.45, 0.55]",
        outcomes=["Yes", "No"]
    )
    print("LLM analysis completed successfully.")
    print(result)

    print("LLM module is ready for use.")
    