import os

from dotenv import load_dotenv
from telethon import TelegramClient
import pandas as pd

# Your Telegram API credentials — get them from https://my.telegram.org
load_dotenv()
api_id = int(os.environ["TELEGRAM_API_ID"])
api_hash = os.environ["TELEGRAM_API_HASH"]

# Create the client
client = TelegramClient('session_name', api_id, api_hash)

# List to store messages
messages = []

async def main():
    channel = 'https://t.me/disclosetv'  # or 'channel_username'
    async for message in client.iter_messages(channel, limit=1000):
        if message.text:  # Only take messages with text
            messages.append({
                'date': message.date.strftime('%Y-%m-%d %H:%M:%S'),
                'text': message.text.replace('\n', ' ')
            })

    # Save to CSV
    df = pd.DataFrame(messages)
    df.to_csv('telegram_news.csv', index=False, encoding='utf-8-sig')
    print(f'Saved {len(messages)} messages to telegram_news.csv')

# Run the client
with client:
    client.loop.run_until_complete(main())
