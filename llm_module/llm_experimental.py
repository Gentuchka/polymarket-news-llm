# llm_module.py

from typing import Literal, List, Dict
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.runnables import RunnableLambda, RunnableSequence
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.runnables import chain

from langchain_deepseek import ChatDeepSeek
from langsmith import traceable
import os, json
from pathlib import Path
from pydantic import BaseModel

from agents.application.prompts import Prompter

# ------------------ Конфиги ------------------ #
TAGS = ["trump", "musk", "israel", "ukraine", "biden"]
DEFAULT_TAG = "general"
MAX_TOKENS_HISTORY = 6000
STATE_DIR = Path("chat_state")

# ------------------ Output Schema ------------------ #
class PricePrediction(BaseModel):
    direction: Literal["up", "down", "no_change"]
    confidence: int
    magnitude: Literal["weak", "moderate", "strong"]

# ------------------ LLM Класс ------------------ #
class NewsLLM:
    def __init__(self, model_name="deepseek-chat", debug=False):
        self.llm = ChatDeepSeek(model=model_name, temperature=0)
        self.parser = JsonOutputParser(pydantic_object=PricePrediction)
        self.debug = debug
        self.prompter = Prompter()

        # Store chat histories per tag
        self.histories: Dict[str, InMemoryChatMessageHistory] = {}

        # Initialize system message per tag
        self._init_system_messages()
        self.prompt = ChatPromptTemplate.from_messages([
                SystemMessage(content=self.prompter.default_system_prompt()),
                MessagesPlaceholder(variable_name="messages"),
                self.parser.get_format_instructions()
        ])

        # Prepare the prompt chain once
        self.chain = self.prompt | self.llm | self.parser

    def _init_system_messages(self):
        # Initialize histories with system prompt for each tag
        for tag in TAGS:
            history = InMemoryChatMessageHistory()
            self.histories[tag] = history

    def _get_tag(self, text: str) -> str:
        lowered = text.lower()
        return next((tag for tag in TAGS if tag in lowered), DEFAULT_TAG)

    @traceable(name="analyze_news")
    def analyze(self, news_text: str, context: str, question: str,
                outcomePrices: List[float], outcomes: List[str]) -> PricePrediction:

        tag = self._get_tag(news_text)

        if tag == DEFAULT_TAG:
            history = InMemoryChatMessageHistory()
            history.add_message(SystemMessage(content=self.prompter.default_system_prompt()))
        else:
            history = self.histories[tag]


        user_prompt = (
            f"CONTEXT:\n{context}\n\n"
            f"NEWS:\n{news_text}\n\n"
            f"MARKET QUESTION:\n{question}\n"
            f"CURRENT PRICES: {outcomes[0]}={int(outcomePrices[0]*100)}, {outcomes[1]}={int(outcomePrices[1]):.3f}"
        )

        history.add_message(HumanMessage(content=user_prompt))
        result = self.chain.invoke({"messages": history.messages})
        history.add_message(SystemMessage(content=json.dumps(result.dict())))

        if tag != DEFAULT_TAG:
            history.add_message(SystemMessage(content=json.dumps(result.dict())))

        return result




# ------------------ Пример использования ------------------ #
if __name__ == "__main__":
    os.environ["LANGCHAIN_API_KEY"] = "your-langsmith-key"  # если нужен langsmith трейсинг

    llm = NewsLLM(debug=True)
    prediction = llm.analyze(
        news_text="Elon Musk started his party registration, July 1.",
        context="Elon Musk is the CEO of Tesla and SpaceX. His actions significantly influence the stock market.",
        question="Will Elon register the America Party by July 31?",
        outcomePrices=[0.45, 0.55],
        outcomes=["Yes", "No"]
    )
    print("Prediction:", prediction)
