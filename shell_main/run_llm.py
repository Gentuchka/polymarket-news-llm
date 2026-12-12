import sys
import os

# Добавляем путь к папке, где лежит main.py
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from main import process_news_wrapper
process_news_wrapper()
