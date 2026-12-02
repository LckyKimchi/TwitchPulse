from collections import deque

# Common Twitch emotes/slang we want to track in analytics
KNOWN_EMOTES = {
    "LUL", "KEKW", "POG", "POGGERS", "OMEGALUL", "GG", "W", "L",
    "CLIP", "HYPE", "ICANT", "LETSGO", "MONKAS", "BASED", "F", "CLAP"
}

def parse_irc_line(raw_line: str):
    """Extracts (channel, username, message) from a raw Twitch IRC chat line."""
    if " PRIVMSG #" not in raw_line:
        return None
    try:
        prefix, rest = raw_line.split(" PRIVMSG #", 1)
        username = prefix.lstrip(":").split("!", 1)[0].strip().lower()
        channel, message = rest.split(" :", 1)
        channel = channel.strip().lower()
        message = message.strip()
        if not username or not message:
            return None
        return channel, username, message
    except ValueError:
        return None

def extract_emote(message: str) -> str:
    """Finds the first recognizable Twitch emote in a chat message, or 'NONE'."""
    for word in message.upper().split():
        clean = word.strip("!?.,")
        if clean in KNOWN_EMOTES:
            return clean
    return "NONE"

class HypeDetector:
    """
    Sliding-window anomaly detector: compares the last 10 seconds of chat speed
    against the last 60 seconds (baseline). Runs in O(1) amortized time per message.
    """
    def __init__(self, short_sec=10.0, baseline_sec=60.0, multiplier=2.5, min_msgs=15, cooldown_sec=15.0):
        self.short_sec = short_sec
        self.baseline_sec = baseline_sec
        self.multiplier = multiplier
        self.min_msgs = min_msgs
        self.cooldown_sec = cooldown_sec
        self.short_window = deque()
        self.baseline_window = deque()
        self.last_alert_ts = -9999.0

    def record(self, ts: float):
        """Adds a message timestamp and returns (is_spike, current_rate, baseline_rate)."""
        self.short_window.append(ts)
        self.baseline_window.append(ts)

        # Slide both windows forward by dropping expired timestamps from the left
        while self.short_window and ts - self.short_window[0] > self.short_sec:
            self.short_window.popleft()
        while self.baseline_window and ts - self.baseline_window[0] > self.baseline_sec:
            self.baseline_window.popleft()

        current_rate = len(self.short_window) / self.short_sec
        baseline_rate = max(len(self.baseline_window) / self.baseline_sec, 0.1)

        is_spike = (
            len(self.short_window) >= self.min_msgs
            and current_rate >= baseline_rate * self.multiplier
            and (ts - self.last_alert_ts) >= self.cooldown_sec
        )
        if is_spike:
            self.last_alert_ts = ts
        return is_spike, round(current_rate, 2), round(baseline_rate, 2)