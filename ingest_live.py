import random
import socket
import ssl
import sys
import time
from detector import HypeDetector, extract_emote, parse_irc_line
from storage import (
    create_indexes, get_connection, init_db,
    insert_messages_batch, log_hype_event, make_msg_id
)

TWITCH_HOST = "irc.chat.twitch.tv"
TWITCH_PORT = 6697  # Encrypted TLS IRC port

def stream_live_channel(channel: str, duration_sec: int = 60, batch_size: int = 25):
    channel = channel.lstrip("#").strip().lower()
    conn = get_connection("twitch.db")
    init_db(conn)
    create_indexes(conn)
    detector = HypeDetector(short_sec=10.0, baseline_sec=60.0, multiplier=2.0, min_msgs=12)

    # Open an encrypted TLS connection to Twitch chat using anonymous read-only mode
    context = ssl.create_default_context()
    raw_sock = socket.create_connection((TWITCH_HOST, TWITCH_PORT), timeout=15)
    irc = context.wrap_socket(raw_sock, server_hostname=TWITCH_HOST)

    nick = f"justinfan{random.randint(10000, 99999)}"
    irc.sendall(f"NICK {nick}\r\n".encode("utf-8"))
    irc.sendall(f"JOIN #{channel}\r\n".encode("utf-8"))

    print(f"Connected to live Twitch chat: #{channel} (listening for {duration_sec}s)...")
    buffer = ""
    batch = []
    total_saved = 0
    end_time = time.time() + duration_sec
    last_flush = time.time()

    try:
        while time.time() < end_time:
            try:
                chunk = irc.recv(4096).decode("utf-8", errors="ignore")
            except socket.timeout:
                continue
            if not chunk:
                break

            buffer += chunk
            lines = buffer.split("\r\n")
            buffer = lines.pop()

            for line in lines:
                # Answer Twitch's heartbeat check so we stay connected
                if line.startswith("PING"):
                    irc.sendall("PONG :tmi.twitch.tv\r\n".encode("utf-8"))
                    continue

                parsed = parse_irc_line(line)
                if not parsed:
                    continue

                chan, user, msg = parsed
                now = time.time()
                emote = extract_emote(msg)
                msg_id = make_msg_id(chan, user, msg, now)
                batch.append((msg_id, chan, user, msg, emote, now))

                # Check real-time sliding window for hype spikes
                is_spike, rate, base = detector.record(now)
                if is_spike:
                    log_hype_event(conn, chan, now, rate, base)
                    print(f"🔥 HYPE SPIKE in #{chan}! {rate} msgs/sec (baseline: {base}/sec)")
                else:
                    print(f"[{chan}] {user}: {msg[:70]}")

                if len(batch) >= batch_size or (time.time() - last_flush) >= 3.0:
                    total_saved += insert_messages_batch(conn, batch)
                    batch.clear()
                    last_flush = time.time()
    finally:
        if batch:
            total_saved += insert_messages_batch(conn, batch)
        irc.close()
        conn.close()
        print(f"\nFinished! Saved {total_saved} live messages from #{channel} into twitch.db")

if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else input("Enter a live Twitch channel name (e.g. jynxzi, xqc, eslcs): ")
    stream_live_channel(target, duration_sec=45)