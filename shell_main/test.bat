@echo off
set PYTHON=python

start "Monitor Live" cmd /k python run_monitor.py
start "RSS Parser" cmd /k python run_rss.py
start "LLM Processor" cmd /k python run_llm.py
start "Telegram Bot" cmd /k python run_bot.py
