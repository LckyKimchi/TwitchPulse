import os
import random
import time
from api import TTLCache
from detector import HypeDetector, extract_emote
from storage import (
    create_indexes, drop_indexes, get_connection, get_minute_velocity,
    get_top_emotes, init_db, insert_messages_batch, log_hype_event, make_msg_id
)

def percentile(values, pct):
    ordered = sorted(values)
    return round(ordered[min(int(len(ordered) * pct), len(ordered) - 1)], 3)

def run_benchmark():
    db_file = "benchmark.db"
    if os.path.exists(db_file):
        os.remove(db_file)

    random.seed(42)
    channels = ["xqc", "kaicenat", "jynxzi", "eslcs", "lirik"]
    sample_msgs = [
        "LUL no way he missed that", "POG insane play!!", "W stream today",
        "KEKW clip it", "GG well played", "OMEGALUL", "hello chat", "LETSGO"
    ]

    # Build 100,000 chat events with realistic hype bursts + ~3% duplicate packets
    events = []
    ts = 1_700_000_000.0
    for i in range(100_000):
        # Every 20,000 messages, simulate a sudden 5x hype burst for 200 messages
        in_burst = (i % 20_000) < 200
        ts += 0.02 if in_burst else 0.35
        chan = "xqc" if in_burst else random.choice(channels)
        user = f"viewer_{random.randint(1, 5000)}"
        msg = "POG HYPE CLIP IT" if in_burst else random.choice(sample_msgs)
        events.append((chan, user, msg, ts))
        if i > 0 and i % 33 == 0:
            events.append(events[-1])  # Inject duplicate network packet

    conn = get_connection(db_file)
    init_db(conn)
    detectors = {c: HypeDetector() for c in channels}

    # 1. Measure Streaming Ingestion + Sliding-Window Hype Detection throughput
    t0 = time.perf_counter()
    batch = []
    inserted = 0
    spikes_detected = 0

    for chan, user, msg, msg_ts in events:
        emote = extract_emote(msg)
        msg_id = make_msg_id(chan, user, msg, msg_ts)
        batch.append((msg_id, chan, user, msg, emote, msg_ts))

        is_spike, rate, base = detectors[chan].record(msg_ts)
        if is_spike:
            spikes_detected += 1
            log_hype_event(conn, chan, msg_ts, rate, base)

        if len(batch) >= 5000:
            inserted += insert_messages_batch(conn, batch)
            batch.clear()

    if batch:
        inserted += insert_messages_batch(conn, batch)

    elapsed = time.perf_counter() - t0
    dupes_skipped = len(events) - inserted

    # 2. Compare Unindexed vs. Indexed SQL Window Function query latency (p95)
    drop_indexes(conn)
    unindexed_ms = []
    for _ in range(25):
        s = time.perf_counter()
        get_top_emotes(conn, "xqc", top_n=5)
        unindexed_ms.append((time.perf_counter() - s) * 1000)

    create_indexes(conn)
    indexed_ms = []
    for _ in range(25):
        s = time.perf_counter()
        res = get_top_emotes(conn, "xqc", top_n=5)
        indexed_ms.append((time.perf_counter() - s) * 1000)

    # 3. Compare Uncached DB query vs. In-Memory TTL Cache latency (p95)
    cache = TTLCache(max_size=100, ttl_sec=30.0)
    cache.set("emotes:xqc:5", res)
    cached_ms = []
    for _ in range(200):
        s = time.perf_counter()
        _ = cache.get("emotes:xqc:5")
        cached_ms.append((time.perf_counter() - s) * 1000)

    conn.close()
    os.remove(db_file)

    print("\n=== REAL TWITCHPULSE BENCHMARK RESULTS ===")
    print(f"Processed: {len(events):,} events in {elapsed:.2f}s ({len(events)/elapsed:,.0f} msgs/sec)")
    print(f"Stored: {inserted:,} unique | Skipped: {dupes_skipped:,} duplicates | Hype Spikes Caught: {spikes_detected}")
    print(f"Top-Emotes SQL p95: Unindexed = {percentile(unindexed_ms, 0.95)} ms -> Indexed = {percentile(indexed_ms, 0.95)} ms")
    print(f"API Cache p95:      DB Query  = {percentile(indexed_ms, 0.95)} ms -> Cached  = {percentile(cached_ms, 0.95)} ms")

if __name__ == "__main__":
    run_benchmark()