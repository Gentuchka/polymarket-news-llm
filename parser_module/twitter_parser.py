import asyncio
import os
from typing import NoReturn

from dotenv import load_dotenv
from twikit import Client, Tweet

load_dotenv()
USERNAME = os.environ["X_USERNAME"]
EMAIL = os.environ["X_EMAIL"]
PASSWORD = os.environ["X_PASSWORD"]

USER_ID = 'disclosetv'
CHECK_INTERVAL = 60

# Initialize client
client = Client('en-US')

def callback(tweet: Tweet) -> None:
    print(f'New tweet posted : {tweet.text}')


async def get_latest_tweet() -> Tweet:
    return (await client.get_user_tweets(USER_ID, 'Replies'))[0]


async def main() -> NoReturn:
    await client.login(
        auth_info_1=USERNAME,
        auth_info_2=EMAIL,
        password=PASSWORD,
        cookies_file='cookies.json'
    )
    before_tweet = await get_latest_tweet()

    while True:
        await asyncio.sleep(CHECK_INTERVAL)
        latest_tweet = await get_latest_tweet()
        if (
            before_tweet != latest_tweet and
            before_tweet.created_at_datetime < latest_tweet.created_at_datetime
        ):
            callable(latest_tweet)
        before_tweet = latest_tweet

async def main2():
    await client.login(
    auth_info_1=USERNAME,
    auth_info_2=EMAIL,
    password=PASSWORD,
    cookies_file='cookies.json'
    )

    user = await client.get_user_by_id(USER_ID)
    user_tweets = await user.get_tweets('Tweets')
    for tweet in user_tweets:
        print(tweet)
    # Get more tweets
    more_user_tweets = await user_tweets.next()


asyncio.run(main())
