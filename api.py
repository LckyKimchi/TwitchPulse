import time
from collections import OrderedDict
from fastapi import FastAPI
from storage import get_connection, get_minute_velocity, get_top_emotes

class TTLCache:
    def __init__(self, max_size: int = 200, ttl_sec: float = 30.0):
        self.max_size = max_size
        self.ttl = ttl_sec
        self._store = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: str):
        item = self._store.get(key)
        if item is None:
            self.misses += 1
            return None
        val, expires_at = item
        if time.perf_counter() > expires_at:
            del self._store[key]
            self.misses += 1
            return None
        self._store.move_to_end(key)
        self.hits += 1
        return val

    def set(self, key: str, val):
        if key in self._store:
            self._store.move_to_end(key)
        elif len(self._store) >= self.max_size:
            self._store.popitem(last=False)
        self._store[key] = (val, time.perf_counter() + self.ttl)

app = FastAPI(title="TwitchPulse Live Analytics API")
cache = TTLCache(max_size=200, ttl_sec=30.0)

@app.get("/channels/{channel}/emotes")
def top_emotes(channel: str, top_n: int = 5):
    key = f"emotes:{channel.lower()}:{top_n}"
    cached = cache.get(key)
    if cached is not None:
        return {"cached": True, "channel": channel, "top_emotes": cached}

    with get_connection("twitch.db") as conn:
        data = get_top_emotes(conn, channel, top_n)
    cache.set(key, data)
    return {"cached": False, "channel": channel, "top_emotes": data}

@app.get("/channels/{channel}/velocity")
def chat_velocity(channel: str, limit: int = 10):
    key = f"vel:{channel.lower()}:{limit}"
    cached = cache.get(key)
    if cached is not None:
        return {"cached": True, "channel": channel, "velocity": cached}

    with get_connection("twitch.db") as conn:
        data = get_minute_velocity(conn, channel, limit)
    cache.set(key, data)
    return {"cached": False, "channel": channel, "velocity": data}

@app.get("/metrics")
def metrics():
    total = cache.hits + cache.misses
    hit_rate = round((cache.hits / total) * 100, 2) if total else 0.0
    return {"cache_hits": cache.hits, "cache_misses": cache.misses, "hit_rate_pct": hit_rate}