"""Agent 1 - Research.

Decides WHAT to search for and WHERE it is allowed to look.
For each candidate source it checks:
  * is there an official API (preferred over scraping web pages)?
  * does robots.txt allow it?
  * is the site reachable from this computer?
  * is the needed API key set?
It writes data/sources.json, which the scraper agent follows.
"""
import os

import requests

from .common import SOURCES_FILE, ensure_dirs, robots_allows, save_json

# Your niche, in the words people actually search with (India focus).
KEYWORDS = {
    "yoga": ["yoga retreat India", "yoga teacher training Rishikesh", "yoga for beginners"],
    "meditation": ["meditation retreat India", "guided meditation for stress"],
    "silent_sadhana": ["vipassana 10 day experience", "silent retreat India", "mouna sadhana"],
    "retreat_events": ["wellness retreat weekend India", "spiritual retreat Himalayas"],
}

# Candidate sources. "check_url" is the exact kind of URL the scraper will call.
CANDIDATES = [
    {
        "name": "youtube",
        "kind": "official API",
        "check_url": "https://www.googleapis.com/youtube/v3/search",
        "needs_env": "YOUTUBE_API_KEY",
        "why": "Video titles, view counts and viewer comments show what people want and ask.",
        "terms": "YouTube API Services Terms - free quota (10,000 units/day).",
    },
    {
        "name": "reddit",
        "kind": "official API (OAuth)",
        "check_url": "https://oauth.reddit.com/r/yoga/search",
        "needs_env": "REDDIT_CLIENT_ID",
        "why": "Honest questions and experiences from r/yoga, r/Meditation, r/vipassana, r/india.",
        "terms": "Reddit Data API terms - fine for personal research; commercial use needs Reddit's OK.",
        # reddit.com robots.txt blocks unknown bots, so we only use the official OAuth API.
        "skip_robots": True,
    },
    {
        "name": "google_trends",
        "kind": "unofficial library (pytrends)",
        "check_url": "https://trends.google.com/trends/api/explore",
        "needs_env": None,
        "why": "Which Indian states search most for each topic, and whether interest is rising.",
        "terms": "No official API; keep requests tiny and occasional.",
        "skip_robots": True,
    },
    {
        "name": "wikimedia_commons",
        "kind": "official API (no key)",
        "check_url": "https://commons.wikimedia.org/w/api.php",
        "needs_env": None,
        "why": "Openly licensed photos/descriptions of yoga and retreat events and where they happen.",
        "terms": "Wikimedia API etiquette: identify the client, go slowly.",
        "skip_robots": True,  # robots.txt is for crawlers; the API is the sanctioned interface
    },
]


def _reachable(url):
    try:
        requests.head(url, timeout=10, allow_redirects=True)
        return True
    except requests.RequestException:
        return False


def run(pilot=True):
    ensure_dirs()
    print("[research] Checking sources...")
    plan = {"keywords": KEYWORDS, "sources": []}
    if pilot:  # tiny pilot: first keyword of each topic only
        plan["keywords"] = {k: v[:1] for k, v in KEYWORDS.items()}

    for c in CANDIDATES:
        src = {k: c[k] for k in ("name", "kind", "why", "terms")}
        status, reason = "ok", "ready"
        if not _reachable(c["check_url"]):
            status, reason = "skipped", "site not reachable from this computer/network"
        elif not c.get("skip_robots") and robots_allows(c["check_url"]) is False:
            status, reason = "skipped", "robots.txt does not allow this URL"
        elif c["needs_env"] and not os.environ.get(c["needs_env"]):
            status, reason = "skipped", f"set the {c['needs_env']} environment variable to enable"
        elif c["name"] == "google_trends":
            try:
                import pytrends  # noqa: F401
            except ImportError:
                status, reason = "skipped", "run: pip install pytrends"
        src["status"], src["reason"] = status, reason
        plan["sources"].append(src)
        print(f"  - {c['name']:<18} {status:<8} {reason}")

    save_json(SOURCES_FILE, plan)
    print(f"[research] Plan saved to {SOURCES_FILE}")
    return plan


if __name__ == "__main__":
    run()
