from detector import HypeDetector, extract_emote, parse_irc_line
from storage import get_connection, get_top_emotes, init_db, insert_messages_batch, make_msg_id

def test_irc_parsing_and_emotes():
    raw = ":ninja!ninja@ninja.tmi.twitch.tv PRIVMSG #xqc :POG what a play!"
    assert parse_irc_line(raw) == ("xqc", "ninja", "POG what a play!")
    assert extract_emote("POG what a play!") == "POG"
    assert parse_irc_line("PING :tmi.twitch.tv") is None

def test_sliding_window_hype_detection():
    det = HypeDetector(short_sec=10.0, baseline_sec=60.0, multiplier=2.5, min_msgs=10)
    # Normal slow chat: 1 message every 2 seconds -> no spike
    for i in range(15):
        spike, _, _ = det.record(i * 2.0)
        assert not spike
    # Sudden burst: 20 messages inside 2 seconds -> must trigger hype spike!
    triggered = any(det.record(30.0 + i * 0.1)[0] for i in range(20))
    assert triggered

def test_deduplication_and_sql_ranking(tmp_path):
    conn = get_connection(str(tmp_path / "t.db"))
    init_db(conn)
    m1 = (make_msg_id("xqc", "u1", "LUL", 100.0), "xqc", "u1", "LUL", "LUL", 100.0)
    m2 = (make_msg_id("xqc", "u2", "LUL", 101.0), "xqc", "u2", "LUL", "LUL", 101.0)
    m3 = (make_msg_id("xqc", "u3", "POG", 102.0), "xqc", "u3", "POG", "POG", 102.0)

    # Pass m1 twice to confirm duplicate is ignored
    added = insert_messages_batch(conn, [m1, m1, m2, m3])
    assert added == 3

    top = get_top_emotes(conn, "xqc", top_n=1)
    assert top == [{"emote": "LUL", "uses": 2, "rank": 1}]
    conn.close()