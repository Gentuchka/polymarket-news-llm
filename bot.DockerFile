# Use Python slim image
FROM python:3.12.11-slim

# Set working directory
WORKDIR /app

# Copy the application code and requirements file from bot_module
COPY bot_module/polymarket_bot.py .
COPY bot_module/bot_requirements.txt .

# Install dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r bot_requirements.txt

# Set environment variables
ENV PYTHONUNBUFFERED=1

# Run the application
CMD ["python", "polymarket_bot.py"]
