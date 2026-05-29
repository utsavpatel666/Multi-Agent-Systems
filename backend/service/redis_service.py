import json
import os
import redis
from dotenv import load_dotenv
from redis.retry import Retry
from redis.backoff import NoBackoff

load_dotenv()

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD") or None
REDIS_EXPIRE_SECONDS = int(os.getenv("REDIS_EXPIRE_SECONDS", 86400))
MAX_HISTORY = int(os.getenv("MAX_HISTORY", 10))
_memory_history_store = {}


redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_DB,
    password=REDIS_PASSWORD,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
    retry=Retry(NoBackoff(), 0)
)


def make_redis_key(chat_key: str) -> str:
    return f"chat:{chat_key}"


def safe_json_loads(data, default):
    if not data or not str(data).strip():
        return default

    try:
        return json.loads(data)
    except Exception:
        return default


def get_history(chat_key: str):
    key = make_redis_key(chat_key)

    try:
        key_type = redis_client.type(key)

        if key_type == "none":
            return []

        if key_type != "string":
            redis_client.delete(key)
            return []

        data = redis_client.get(key)
        history = safe_json_loads(data, [])
        _memory_history_store[chat_key] = history
        return history

    except redis.RedisError:
        return _memory_history_store.get(chat_key, [])


def save_message(chat_key: str, user_query: str, ai_response: str):
    key = make_redis_key(chat_key)

    history = get_history(chat_key)

    history.append({
        "user_query": user_query,
        "ai_response": ai_response
    })

    history = history[-MAX_HISTORY:]
    _memory_history_store[chat_key] = history

    try:
        redis_client.set(
            key,
            json.dumps(history, ensure_ascii=False),
            ex=REDIS_EXPIRE_SECONDS
        )
    except redis.RedisError:
        return


def get_all_sessions():
    all_data = {}

    try:
        keys = redis_client.keys("chat:*")

        for key in keys:
            key_type = redis_client.type(key)

            if key_type != "string":
                continue

            data = redis_client.get(key)
            session_id = key.replace("chat:", "", 1)

            all_data[session_id] = safe_json_loads(data, [])

    except redis.RedisError:
        return {}

    return all_data
