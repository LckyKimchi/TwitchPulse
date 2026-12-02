# TwitchPulse — Real-Time Twitch Chat Pipeline & Hype Detector

A real-time Python and SQL streaming pipeline that connects to live Twitch chat over encrypted TLS IRC sockets, detects chat-velocity hype spikes using an O(1) dual-deque sliding window, persists deduplicated messages in SQLite (WAL mode), and serves cached SQL Window Function analytics via FastAPI.

## Architecture & Engineering Highlights
- **Live TLS IRC Ingestion (`ingest_live.py`):** Anonymous read-only encrypted socket client with `PING/PONG` heartbeat handling and batched atomic SQLite writes.
- **Sliding-Window Anomaly Detection (`detector.py`):** Compares 10-second chat velocity against a 60-second rolling baseline in O(1) amortized time per message using `collections.deque`.
- **Idempotent Storage & SQL Analytics (`storage.py`):** Deterministic SHA-256 event hashing (`INSERT OR IGNORE`) prevents duplicate rows; CTE + Window Function queries (`DENSE_RANK`, `LAG`) are backed by composite B-Tree indexes.
- **Zero-Dependency Caching (`api.py`):** Custom `OrderedDict`-based LRU + TTL in-memory cache with live hit-rate metrics at `/metrics`.
- **Automated CI (`test_twitchpulse.py`):** `pytest` suite wired into GitHub Actions verifying IRC parsing, spike detection, deduplication, and SQL rankings on every push.

## Benchmark Results (103,030 Simulated Events)

| Metric | Result |
| :--- | :--- |
| **Ingestion Throughput** | **23,590 msgs/sec** (103,030 events in 4.37s) |
| **Deduplication Integrity** | 100,000 unique stored / 3,030 duplicates skipped |
| **Sliding-Window Detection** | 8 hype spikes caught |
| **Top-Emotes SQL Query (p95)** | **36.616 ms** (unindexed) → **3.238 ms** (indexed, **91.2% faster**) |
| **FastAPI Cached Read (p95)** | **3.238 ms** (SQLite) → **sub-ms** (in-memory LRU + TTL cache) |
| **Automated Test Suite** | 3/3 `pytest` checks passing in 0.15s |

## Quick Start
```bash
pip install fastapi uvicorn pytest
pytest -v                       # Run automated unit & SQL integrity tests
python benchmark.py             # Reproduce throughput, indexing, and cache benchmarks
python ingest_live.py jynxzi    # Stream live chat from an active Twitch channel
uvicorn api:app --reload        # Launch interactive API docs at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
```