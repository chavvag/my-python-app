"""Agent 2 - Scraper.

Follows data/sources.json from the research agent and collects a SMALL batch
from every source marked "ok". Uses official APIs only, waits between calls,
and saves raw results to data/raw/<source>.json for the data agent.
"""
import os
from datetime import datetime, timezone

import requests

from .common import RAW_DIR, SOURCES_FILE, USER_AGENT, ensure_dirs, load_json, polite_get, save_json


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- YouTube Data API v3 ----------
def scrape_youtube(queries, per_query, comments_per_video):
    key = os.environ["YOUTUBE_API_KEY"]
    api = "https://www.googleapis.com/youtube/v3"
    items = []
    for topic, q in queries:
        r = polite_get(f"{api}/search", params={
            "part": "snippet", "q": q, "type": "video", "maxResults": per_query,
            "regionCode": "IN", "relevanceLanguage": "en", "key": key})
        r.raise_for_status()
        ids = [it["id"]["videoId"] for it in r.json().get("items", [])]
        if not ids:
            continue
        stats = polite_get(f"{api}/videos", params={
            "part": "snippet,statistics", "id": ",".join(ids), "key": key}).json()
        for v in stats.get("items", []):
            sn, st = v["snippet"], v.get("statistics", {})
            items.append({
                "kind": "video", "topic": topic, "query": q, "native_id": v["id"],
                "title": sn.get("title"), "text": sn.get("description", "")[:1000],
                "author": sn.get("channelTitle"), "published_at": sn.get("publishedAt"),
                "url": f"https://www.youtube.com/watch?v={v['id']}",
                "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)), "fetched_at": _now()})
            if comments_per_video:
                c = polite_get(f"{api}/commentThreads", params={
                    "part": "snippet", "videoId": v["id"], "maxResults": comments_per_video,
                    "order": "relevance", "textFormat": "plainText", "key": key})
                if c.status_code != 200:   # comments can be turned off on a video
                    continue
                for t in c.json().get("items", []):
                    cs = t["snippet"]["topLevelComment"]["snippet"]
                    items.append({
                        "kind": "comment", "topic": topic, "query": q, "native_id": t["id"],
                        "title": sn.get("title"), "text": cs.get("textDisplay", ""),
                        "author": cs.get("authorDisplayName"), "published_at": cs.get("publishedAt"),
                        "url": f"https://www.youtube.com/watch?v={v['id']}",
                        "likes": int(cs.get("likeCount", 0)), "fetched_at": _now()})
    return items


# ---------- Reddit official API (app-only OAuth) ----------
def scrape_reddit(queries, per_query):
    auth = requests.auth.HTTPBasicAuth(os.environ["REDDIT_CLIENT_ID"], os.environ.get("REDDIT_CLIENT_SECRET", ""))
    tok = requests.post("https://www.reddit.com/api/v1/access_token", auth=auth,
                        data={"grant_type": "client_credentials"},
                        headers={"User-Agent": USER_AGENT}, timeout=20)
    tok.raise_for_status()
    headers = {"Authorization": f"bearer {tok.json()['access_token']}", "User-Agent": USER_AGENT}
    items = []
    for topic, q in queries:
        r = polite_get("https://oauth.reddit.com/search", headers=headers, params={
            "q": q, "limit": per_query, "sort": "relevance", "t": "year", "type": "link"})
        r.raise_for_status()
        for child in r.json()["data"]["children"]:
            p = child["data"]
            items.append({
                "kind": "post", "topic": topic, "query": q, "native_id": p["id"],
                "title": p.get("title"), "text": (p.get("selftext") or "")[:2000],
                "author": p.get("author"), "group": "r/" + p.get("subreddit", ""),
                "published_at": datetime.fromtimestamp(p["created_utc"], timezone.utc).isoformat(),
                "url": "https://www.reddit.com" + p.get("permalink", ""),
                "likes": p.get("score", 0), "comments": p.get("num_comments", 0), "fetched_at": _now()})
    return items


# ---------- Google Trends (pytrends, unofficial) ----------
def scrape_google_trends(queries):
    from pytrends.request import TrendReq
    terms = ["yoga retreat", "meditation retreat", "vipassana", "silent retreat", "wellness retreat"]
    py = TrendReq(hl="en-US", tz=330)            # tz=330 -> India time
    py.build_payload(terms, geo="IN", timeframe="today 12-m")
    by_region = py.interest_by_region(resolution="REGION", inc_low_vol=True)
    items = []
    for region, row in by_region.iterrows():
        for term in terms:
            items.append({"kind": "trend_region", "topic": term, "query": term,
                          "native_id": f"{term}|{region}", "region": region,
                          "value": int(row[term]), "fetched_at": _now()})
    return items


# ---------- Wikimedia Commons API (no key) ----------
def scrape_wikimedia_commons(queries, per_query):
    items = []
    for topic, q in queries:
        r = polite_get("https://commons.wikimedia.org/w/api.php", params={
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": q, "gsrnamespace": 6, "gsrlimit": per_query,
            "prop": "imageinfo", "iiprop": "url|extmetadata",
            "iiextmetadatafilter": "ImageDescription|DateTimeOriginal|Categories|LicenseShortName"})
        if r.status_code != 200:
            print(f"    commons returned HTTP {r.status_code}; skipping '{q}'")
            continue
        for page in r.json().get("query", {}).get("pages", {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata", {})
            items.append({
                "kind": "media", "topic": topic, "query": q, "native_id": str(page["pageid"]),
                "title": page.get("title", "").removeprefix("File:"),
                "text": meta.get("ImageDescription", {}).get("value", ""),
                "group": meta.get("Categories", {}).get("value", ""),
                "published_at": meta.get("DateTimeOriginal", {}).get("value", ""),
                "url": info.get("descriptionurl"), "license": meta.get("LicenseShortName", {}).get("value"),
                "fetched_at": _now()})
    return items


def run(pilot=True):
    ensure_dirs()
    plan = load_json(SOURCES_FILE)
    if not plan:
        raise SystemExit("Run the research agent first (python main.py).")
    queries = [(topic, q) for topic, qs in plan["keywords"].items() for q in qs]
    per_query = 3 if pilot else 25
    total = 0
    for src in plan["sources"]:
        name = src["name"]
        if src["status"] != "ok":
            print(f"[scraper] {name}: skipped ({src['reason']})")
            continue
        print(f"[scraper] {name}: collecting...")
        try:
            if name == "youtube":
                items = scrape_youtube(queries, per_query, comments_per_video=3 if pilot else 20)
            elif name == "reddit":
                items = scrape_reddit(queries, per_query)
            elif name == "google_trends":
                items = scrape_google_trends(queries)
            elif name == "wikimedia_commons":
                items = scrape_wikimedia_commons(queries, per_query)
            else:
                continue
        except Exception as exc:          # one source failing should not stop the others
            print(f"[scraper] {name}: failed - {exc}")
            continue
        save_json(RAW_DIR / f"{name}.json", items)
        print(f"[scraper] {name}: {len(items)} items")
        total += len(items)
    print(f"[scraper] Done, {total} raw items in {RAW_DIR}")
    return total


if __name__ == "__main__":
    run()
