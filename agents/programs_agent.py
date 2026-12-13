"""Agent 6 - Programs (competitor research).

For each centre in the `centers` table that has a website, reads the pages
the centre publishes about its offers and records, per package / programme:
  * name, duration, price and currency, what is included
  * how it is organised: residential or day, online or in person,
    stated batch size, start dates, how people book (form, WhatsApp, email,
    marketplace such as BookRetreats)

It also stores PUBLIC, AGGREGATE "size" signals for each centre - never a
list of people:
  * claims on the site such as "10,000+ students trained"
  * stated batch sizes / capacity
  * Google review count and rating (from the centers agent, if a key was set)
  * YouTube subscriber count of the centre's official channel (if
    YOUTUBE_API_KEY is set)

Rules: robots.txt is respected, only pages on the centre's own domain, at most
a few pages per site, a pause between requests.

Writes tables `center_programs` and `center_signals` in data/audience.db, and
output/programs.csv + output/programs_report.md.
"""
import csv
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from .common import DB_FILE, OUTPUT_DIR, ensure_dirs, polite_get, robots_allows

PROGRAM_LINK_WORDS = re.compile(
    r"program|programme|course|retreat|package|training|ttc|teacher|workshop|camp|"
    r"fee|price|tariff|schedule|calendar|dates|event|stay|accommodation|vipassana|sadhana", re.I)

PRICE = re.compile(
    r"(?:₹|rs\.?|inr|usd|us\$|\$|€|eur)\s?\d[\d,]*(?:\.\d+)?(?:\s?/-)?"
    r"|\d[\d,]{2,}(?:\.\d+)?\s?(?:inr|usd|eur|rupees|/-)", re.I)
DURATION = re.compile(
    r"\b\d{1,3}\s?(?:-|to|–)?\s?\d{0,3}\s?(?:days?|nights?|weeks?|months?|hours?|hrs?)\b", re.I)
BATCH = re.compile(
    r"(?:max(?:imum)?\.?|limited to|only|batch of|group of|up to)\s+\d{1,3}\s+"
    r"(?:students|participants|people|seats|guests|yogis)", re.I)
REACH = re.compile(
    r"(?:over|more than|\d+\+?)\s*[\d,]*\+?\s*(?:lakh\s+|thousand\s+)?"
    r"(?:students|participants|people|yogis|seekers|graduates|guests)\s+"
    r"(?:trained|have attended|attended|served|from|graduated|certified|visited)", re.I)
MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
DATE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTHS}\b|\b{MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?\b",
                  re.I)
MARKETPLACES = ["bookretreats", "bookyogaretreats", "tripaneer", "retreat.guru", "yogaalliance",
                "booking.com", "airbnb", "makemytrip", "townscript", "insider.in", "eventbrite"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS center_programs (
    center_id TEXT, center_name TEXT, page_url TEXT, program TEXT,
    duration TEXT, price TEXT, includes TEXT, residential INTEGER, online INTEGER,
    in_person INTEGER, batch_size TEXT, start_dates TEXT, booking TEXT, snippet TEXT,
    fetched_at TEXT,
    PRIMARY KEY (center_id, page_url, program)
);
CREATE TABLE IF NOT EXISTS center_signals (
    center_id TEXT, center_name TEXT, signal TEXT, value TEXT, source_url TEXT, fetched_at TEXT,
    PRIMARY KEY (center_id, signal, value)
);
"""
PROGRAM_COLS = ["center_id", "center_name", "page_url", "program", "duration", "price",
                "includes", "residential", "online", "in_person", "batch_size", "start_dates",
                "booking", "snippet", "fetched_at"]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _uniq(items, limit=4):
    out = []
    for i in items:
        i = re.sub(r"\s+", " ", i).strip()
        if i and i.lower() not in (o.lower() for o in out):
            out.append(i)
    return "; ".join(out[:limit])


def get_page(url):
    if robots_allows(url) is False:
        return None
    try:
        r = polite_get(url, timeout=20)
    except requests.RequestException:
        return None
    if r.status_code != 200 or "html" not in r.headers.get("Content-Type", ""):
        return None
    return r.text


def program_links(soup, base_url, limit):
    """Links on the centre's own site that look like programme / price pages."""
    home = urlparse(base_url).netloc.removeprefix("www.")
    links = []
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, a["href"]).split("#")[0]
        if urlparse(url).netloc.removeprefix("www.") != home or url in links:
            continue
        if PROGRAM_LINK_WORDS.search(a.get_text(" ") + " " + urlparse(url).path):
            links.append(url)
    return links[:limit]


def booking_methods(soup, text):
    low = text.lower()
    hrefs = " ".join(a["href"].lower() for a in soup.find_all("a", href=True))
    found = []
    if "wa.me" in hrefs or "whatsapp" in hrefs or "whatsapp" in low:
        found.append("whatsapp")
    if soup.find("form") or re.search(r"book now|register now|apply now|enquire now", low):
        found.append("website form")
    if "mailto:" in hrefs:
        found.append("email")
    if re.search(r"razorpay|paypal|stripe|instamojo|payu", hrefs + low):
        found.append("online payment")
    found += [m for m in MARKETPLACES if m in hrefs]
    return ", ".join(found)


def sections(soup):
    """Split a page into (heading, text) blocks using its h1-h4 headings."""
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()
    blocks, heading, buf = [], None, []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "span", "div"]):
        if el.name in ("h1", "h2", "h3", "h4"):
            if heading or buf:
                blocks.append((heading, " ".join(buf)))
            heading, buf = el.get_text(" ", strip=True), []
        elif not el.find(["p", "li", "div", "td"]):          # leaf text only, avoids repeats
            t = el.get_text(" ", strip=True)
            if t:
                buf.append(t)
    blocks.append((heading, " ".join(buf)))
    return blocks


def parse_programs(page_html, page_url, center):
    soup = BeautifulSoup(page_html, "html.parser")
    full_text = soup.get_text(" ", strip=True)
    booking = booking_methods(soup, full_text)
    title = soup.title.get_text(strip=True) if soup.title else page_url
    programs, signals = [], []
    for heading, text in sections(soup):
        blob = f"{heading or ''} {text}"
        prices, durations = PRICE.findall(blob), DURATION.findall(blob)
        if not (prices or durations) or len(text) < 30:
            continue
        low = blob.lower()
        incl = re.search(r"(?:includes?|included|inclusive of)[:\s]+([^.]{10,160})", blob, re.I)
        programs.append({
            "center_id": center["id"], "center_name": center["name"], "page_url": page_url,
            "program": (heading or title)[:120], "duration": _uniq(durations, 3),
            "price": _uniq(prices, 4), "includes": incl.group(1).strip() if incl else None,
            "residential": int(bool(re.search(r"accommodation|residential|stay|room|meals|"
                                              r"lodging|boarding", low))),
            "online": int(bool(re.search(r"\bonline\b|zoom|live class|virtual", low))),
            "in_person": int(bool(re.search(r"in[- ]person|on[- ]?site|campus|at the ashram|"
                                            r"offline|residential", low))),
            "batch_size": _uniq(BATCH.findall(blob), 2), "start_dates": _uniq(DATE.findall(blob), 4),
            "booking": booking, "snippet": text[:300], "fetched_at": _now(),
        })
    for m in set(REACH.findall(full_text)):
        signals.append((center["id"], center["name"], "claimed_reach", m.strip(), page_url))
    for m in set(BATCH.findall(full_text)):
        signals.append((center["id"], center["name"], "stated_batch_size", m.strip(), page_url))
    return programs, signals, soup


def youtube_subscribers(channel_url):
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key or not channel_url:
        return None
    path = urlparse(channel_url).path.strip("/")
    params = {"part": "statistics", "key": key}
    if path.startswith("@"):
        params["forHandle"] = path
    elif path.startswith("channel/"):
        params["id"] = path.split("/")[1]
    else:
        return None
    try:
        r = polite_get("https://www.googleapis.com/youtube/v3/channels", params=params)
        items = r.json().get("items", []) if r.status_code == 200 else []
    except (requests.RequestException, ValueError):
        return None
    stats = items[0]["statistics"] if items else {}
    return None if stats.get("hiddenSubscriberCount") else stats.get("subscriberCount")


def run(pilot=True, max_sites=None, pages_per_site=None):
    ensure_dirs()
    max_sites = (8 if pilot else 150) if max_sites is None else max_sites
    pages_per_site = (3 if pilot else 6) if pages_per_site is None else pages_per_site
    con = sqlite3.connect(DB_FILE)
    con.executescript(SCHEMA)
    con.row_factory = sqlite3.Row
    try:
        centers = [dict(r) for r in con.execute(
            "SELECT * FROM centers WHERE website IS NOT NULL AND website != '' "
            "AND id NOT IN (SELECT center_id FROM center_programs) ORDER BY rating_count DESC, name "
            "LIMIT ?", (max_sites,))]
    except sqlite3.OperationalError:
        print("[programs] No centers table yet - run the centers agent first.")
        return None
    print(f"[programs] Reading the websites of {len(centers)} centres ...")
    n_prog, seen = 0, set()
    for c in centers:
        home = c["website"] if c["website"].startswith("http") else "https://" + c["website"]
        site = urlparse(home).netloc.removeprefix("www.")
        if site in seen:          # same centre found in both OpenStreetMap and Google
            continue
        seen.add(site)
        page = get_page(home)
        if page is None:
            print(f"[programs]   {c['name'][:45]:45} skipped (robots.txt, offline or not HTML)")
            continue
        programs, signals, soup = parse_programs(page, home, c)
        for url in program_links(soup, home, pages_per_site):
            sub = get_page(url)
            if sub:
                p, s, _ = parse_programs(sub, url, c)
                programs += p
                signals += s
        if c.get("rating_count"):
            signals.append((c["id"], c["name"], "google_review_count",
                            str(c["rating_count"]), c["source_url"]))
            signals.append((c["id"], c["name"], "google_rating", str(c["rating"]), c["source_url"]))
        subs = youtube_subscribers(c.get("youtube"))
        if subs:
            signals.append((c["id"], c["name"], "youtube_subscribers", subs, c["youtube"]))
        con.executemany(f"INSERT OR REPLACE INTO center_programs VALUES "
                        f"({','.join('?' * len(PROGRAM_COLS))})",
                        [[p[k] for k in PROGRAM_COLS] for p in programs])
        con.executemany("INSERT OR REPLACE INTO center_signals VALUES (?,?,?,?,?,?)",
                        [(*s, _now()) for s in signals])
        con.commit()
        n_prog += len(programs)
        print(f"[programs]   {c['name'][:45]:45} {len(programs)} offers, {len(signals)} size signals")
    csv_file, report = export(con)
    con.close()
    print(f"[programs] Added {n_prog} offers.\n[programs] Spreadsheet: {csv_file}\n"
          f"[programs] Summary: {report}")
    return csv_file


def export(con):
    rows = [dict(r) for r in con.execute(
        f"SELECT {','.join(PROGRAM_COLS)} FROM center_programs ORDER BY center_name")]
    csv_file = OUTPUT_DIR / "programs.csv"
    with open(csv_file, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=PROGRAM_COLS)
        w.writeheader()
        w.writerows(rows)
    signals = [dict(r) for r in con.execute(
        "SELECT center_name, signal, value FROM center_signals ORDER BY center_name, signal")]
    with open(OUTPUT_DIR / "center_signals.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["center_name", "signal", "value"])
        w.writeheader()
        w.writerows(signals)

    n_centres = len({r["center_id"] for r in rows})
    durations = Counter(d.strip().lower() for r in rows for d in (r["duration"] or "").split(";") if d)
    bookings = Counter(b.strip() for r in rows for b in (r["booking"] or "").split(",") if b.strip())
    share = lambda k: f"{sum(r[k] for r in rows) / max(len(rows), 1):.0%}"
    lines = ["# What wellness centres sell and how they run it", "",
             f"{len(rows)} offers found on the websites of {n_centres} centres.", "",
             "## How offers are organised", "",
             f"* Residential (stay / meals mentioned): {share('residential')} of offers",
             f"* Online: {share('online')} of offers", f"* In person: {share('in_person')} of offers",
             "", "## Most common durations", ""]
    lines += [f"* {d}: {n}" for d, n in durations.most_common(10)]
    lines += ["", "## How people book", ""] + [f"* {b}: {n} offers" for b, n in bookings.most_common()]
    lines += ["", "## Offers with a price", "", "| Centre | Offer | Duration | Price |",
              "|---|---|---|---|"]
    lines += [f"| {r['center_name']} | {r['program'][:60]} | {r['duration'] or ''} | {r['price']} |"
              for r in rows if r["price"]][:40]
    if signals:
        lines += ["", "## Public size signals (aggregate only)", "", "| Centre | Signal | Value |",
                  "|---|---|---|"]
        lines += [f"| {s['center_name']} | {s['signal']} | {s['value']} |" for s in signals][:60]
    report = OUTPUT_DIR / "programs_report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_file, report


if __name__ == "__main__":
    run()
