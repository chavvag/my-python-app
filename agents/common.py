"""Shared helpers: folders, polite HTTP requests, robots.txt checks."""
import json
import time
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"          # raw downloads + SQLite database (gitignored)
OUTPUT_DIR = ROOT / "output"      # reports (gitignored)
RAW_DIR = DATA_DIR / "raw"
SOURCES_FILE = DATA_DIR / "sources.json"
DB_FILE = DATA_DIR / "audience.db"

USER_AGENT = "wellness-audience-pilot/0.1 (small research script; python-requests)"
PAUSE_SECONDS = 1.5               # wait between requests so we never hammer a site

_robots_cache = {}
_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


def ensure_dirs():
    for d in (DATA_DIR, RAW_DIR, OUTPUT_DIR):
        d.mkdir(parents=True, exist_ok=True)


def robots_allows(url):
    """Return True if the site's robots.txt lets our user agent fetch this URL."""
    parts = urlparse(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            resp = _session.get(base + "/robots.txt", timeout=15)
            if resp.status_code >= 400:
                rp.parse([])            # no robots.txt = no rules
            else:
                rp.parse(resp.text.splitlines())
        except requests.RequestException:
            return None                  # could not check (site unreachable)
        _robots_cache[base] = rp
    return _robots_cache[base].can_fetch(USER_AGENT, url)


def polite_get(url, params=None, headers=None, timeout=20):
    """GET with our user agent, a pause, and one retry on 429/5xx."""
    for attempt in range(2):
        time.sleep(PAUSE_SECONDS)
        resp = _session.get(url, params=params, headers=headers, timeout=timeout)
        if resp.status_code in (429, 500, 502, 503) and attempt == 0:
            time.sleep(10)
            continue
        return resp
    return resp


def polite_post(url, data=None, json_body=None, headers=None, timeout=200):
    """POST with our user agent, a pause, and one retry on 429/5xx."""
    for attempt in range(2):
        time.sleep(PAUSE_SECONDS)
        resp = _session.post(url, data=data, json=json_body, headers=headers, timeout=timeout)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
            time.sleep(30)
            continue
        return resp
    return resp


def save_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def load_json(path, default=None):
    if not Path(path).exists():
        return default
    return json.loads(Path(path).read_text(encoding="utf-8"))
