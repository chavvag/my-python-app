"""Agent 3 - Data.

Reads data/raw/*.json, cleans it and stores it in one SQLite database
(data/audience.db). Cleaning steps:
  * strip HTML tags and extra spaces
  * drop empty rows and duplicates
  * replace author names with a short anonymous code (privacy)
  * tag each row with niche topics and Indian places it mentions
"""
import hashlib
import html
import json
import re
import sqlite3

from .common import DB_FILE, RAW_DIR, ensure_dirs

TOPIC_WORDS = {
    "yoga": ["yoga", "asana", "pranayama", "hatha", "ashtanga", "ytt"],
    "meditation": ["meditation", "meditate", "mindfulness", "dhyana", "breathwork"],
    "silent_sadhana": ["vipassana", "silent", "silence", "mouna", "mauna", "noble silence", "sadhana"],
    "retreat_events": ["retreat", "workshop", "camp", "festival", "event", "ashram", "weekend"],
}
PLACES = ["Rishikesh", "Haridwar", "Dharamshala", "Dharamkot", "Goa", "Kerala", "Mysore", "Mysuru",
          "Bengaluru", "Bangalore", "Pune", "Mumbai", "Delhi", "Himalaya", "Uttarakhand", "Himachal",
          "Varanasi", "Pondicherry", "Puducherry", "Igatpuri", "Coimbatore", "Hyderabad", "Chennai",
          "Kolkata", "Andhra", "Telangana", "Tamil Nadu", "Karnataka", "Punjab", "Ladakh", "Sikkim"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,          -- source:native_id
    source TEXT, kind TEXT, topic TEXT, query TEXT,
    title TEXT, text TEXT, author_code TEXT, grp TEXT,
    published_at TEXT, url TEXT, license TEXT,
    views INTEGER, likes INTEGER, comments INTEGER,
    topic_tags TEXT, places TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS trends (
    term TEXT, region TEXT, value INTEGER, fetched_at TEXT,
    PRIMARY KEY (term, region)
);
"""


def clean_text(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def author_code(name):
    return hashlib.sha256(name.encode()).hexdigest()[:10] if name else None


def tags_for(text):
    low = text.lower()
    topics = [t for t, words in TOPIC_WORDS.items() if any(w in low for w in words)]
    places = sorted({p for p in PLACES if p.lower() in low})
    return ",".join(topics), ",".join(places)


def run(pilot=True):
    ensure_dirs()
    con = sqlite3.connect(DB_FILE)
    con.executescript(SCHEMA)
    added = skipped = 0
    for raw_file in sorted(RAW_DIR.glob("*.json")):
        source = raw_file.stem
        for it in json.loads(raw_file.read_text(encoding="utf-8")):
            if it["kind"] == "trend_region":
                con.execute("INSERT OR REPLACE INTO trends VALUES (?,?,?,?)",
                            (it["topic"], it["region"], it["value"], it["fetched_at"]))
                added += 1
                continue
            title, text = clean_text(it.get("title")), clean_text(it.get("text"))
            if not (title or text):
                skipped += 1
                continue
            group = clean_text(it.get("group"))
            topic_tags, places = tags_for(f"{title} {text} {group}")
            cur = con.execute(
                "INSERT OR IGNORE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"{source}:{it['native_id']}", source, it["kind"], it.get("topic"), it.get("query"),
                 title, text, author_code(it.get("author")), group, it.get("published_at"),
                 it.get("url"), it.get("license"), it.get("views"), it.get("likes"),
                 it.get("comments"), topic_tags, places, it.get("fetched_at")))
            if cur.rowcount:
                added += 1
            else:
                skipped += 1   # duplicate
    con.commit()
    n_items = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    n_trends = con.execute("SELECT COUNT(*) FROM trends").fetchone()[0]
    con.close()
    print(f"[data] Added {added} rows, skipped {skipped} (empty/duplicate). "
          f"Database now has {n_items} items and {n_trends} trend rows: {DB_FILE}")
    return n_items


if __name__ == "__main__":
    run()
