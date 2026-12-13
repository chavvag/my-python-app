"""Agent 5 - Centers.

Builds a list of ashrams, yoga studios, meditation / Vipassana centres and
retreat centres in India, with the PUBLIC business details each centre
publishes about itself: name, type, address, map location, website, business
phone / email, and its official Instagram / Facebook / YouTube / WhatsApp
business link.

It never collects data about individual people (customers, visitors,
reviewers): no personal phone numbers, no personal profiles, no reviews.

Sources, in order:
  1. OpenStreetMap through the Overpass API (free, no key, open data under
     the ODbL licence - credit "(c) OpenStreetMap contributors").
  2. The centre's own website: the home page (and its contact page), only if
     robots.txt allows it, to find the links the centre itself publishes.
  3. Optional: Google Places API (New), only if GOOGLE_PLACES_API_KEY is set.
     Adds rating, review COUNT and phone. Google's terms allow keeping only
     the place ID long-term, so treat these rows as a fresh lookup.

Results go to the `centers` table in data/audience.db, plus
output/centers.csv (one row per centre, duplicates merged) and
output/centers_report.md (counts and contact coverage).
"""
import csv
import html
import os
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests

from .common import (DATA_DIR, DB_FILE, OUTPUT_DIR, ensure_dirs, polite_get, polite_post,
                     robots_allows, save_json)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
RAW_CENTERS_DIR = DATA_DIR / "centers_raw"   # kept apart from data/raw (the audience agents)

# State name -> ISO 3166-2 code that OpenStreetMap uses for the state boundary.
STATES = {
    "Andhra Pradesh": "IN-AP", "Arunachal Pradesh": "IN-AR", "Assam": "IN-AS", "Bihar": "IN-BR",
    "Chhattisgarh": "IN-CT", "Goa": "IN-GA", "Gujarat": "IN-GJ", "Haryana": "IN-HR",
    "Himachal Pradesh": "IN-HP", "Jharkhand": "IN-JH", "Karnataka": "IN-KA", "Kerala": "IN-KL",
    "Madhya Pradesh": "IN-MP", "Maharashtra": "IN-MH", "Manipur": "IN-MN", "Meghalaya": "IN-ML",
    "Mizoram": "IN-MZ", "Nagaland": "IN-NL", "Odisha": "IN-OR", "Punjab": "IN-PB",
    "Rajasthan": "IN-RJ", "Sikkim": "IN-SK", "Tamil Nadu": "IN-TN", "Telangana": "IN-TG",
    "Tripura": "IN-TR", "Uttar Pradesh": "IN-UP", "Uttarakhand": "IN-UT", "West Bengal": "IN-WB",
    "Delhi": "IN-DL", "Jammu and Kashmir": "IN-JK", "Ladakh": "IN-LA", "Puducherry": "IN-PY",
    "Chandigarh": "IN-CH",
}
PILOT_STATES = ["Uttarakhand", "Kerala"]
FULL_STATES = ["Uttarakhand", "Kerala", "Himachal Pradesh", "Karnataka", "Goa", "Tamil Nadu",
               "Andhra Pradesh", "Telangana", "Maharashtra", "Puducherry"]

NAME_WORDS = "ashram|ashrama|yoga|meditation|vipassana|dhamma|retreat|dhyan|sadhana|satsang"

# Kind of centre, decided from its name and tags. First match wins.
KINDS = [
    ("vipassana_centre", r"vipassana|dhamma"),
    ("ashram", r"ashram"),
    ("meditation_centre", r"meditation|dhyan|sadhana|satsang"),
    ("yoga_centre", r"yoga"),
    ("retreat_centre", r"retreat"),
]

# Links a centre puts on its own site. Share buttons and single posts are skipped.
SOCIAL_PATTERNS = {
    "instagram": r"https?://(?:www\.)?instagram\.com/(?!p/|reel/|explore/|share)[A-Za-z0-9_.]+/?",
    "facebook": r"https?://(?:www\.|m\.)?facebook\.com/(?!sharer|share|dialog|plugins|tr\b)[A-Za-z0-9_.\-/?=]+",
    "youtube": r"https?://(?:www\.)?youtube\.com/(?:@|channel/|c/|user/)[A-Za-z0-9_.\-]+",
    "whatsapp": r"https?://(?:wa\.me|api\.whatsapp\.com/send\?phone=)/?\+?[0-9]{8,15}",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS centers (
    id TEXT PRIMARY KEY,            -- osm:node/123 or google:<place id>
    source TEXT, name TEXT, kind TEXT, state TEXT, city TEXT, address TEXT, postcode TEXT,
    lat REAL, lon REAL, website TEXT, phone TEXT, email TEXT, whatsapp TEXT,
    instagram TEXT, facebook TEXT, youtube TEXT, opening_hours TEXT,
    rating REAL, rating_count INTEGER, source_url TEXT, license TEXT,
    contact_from TEXT, fetched_at TEXT
);
"""
COLUMNS = ["id", "source", "name", "kind", "state", "city", "address", "postcode", "lat", "lon",
           "website", "phone", "email", "whatsapp", "instagram", "facebook", "youtube",
           "opening_hours", "rating", "rating_count", "source_url", "license", "contact_from",
           "fetched_at"]


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def kind_for(name, tags):
    low = (name or "").lower()
    for kind, pattern in KINDS:
        if re.search(pattern, low):
            return kind
    if tags.get("sport") == "yoga":
        return "yoga_centre"
    return "other"


# ---------------------------------------------------------------- OpenStreetMap
def overpass_query(iso_code):
    return f"""
[out:json][timeout:180];
area["ISO3166-2"="{iso_code}"]["admin_level"="4"]->.a;
(
  nwr["sport"="yoga"](area.a);
  nwr["name"~"{NAME_WORDS}",i][!"highway"][!"railway"][!"public_transport"][!"route"][!"place"][!"boundary"][!"waterway"](area.a);
);
out center tags;
"""


def _first(tags, *keys):
    for k in keys:
        if tags.get(k):
            return tags[k].split(";")[0].strip()
    return None


def osm_row(el, state, fetched_at):
    tags = el.get("tags", {})
    name = tags.get("name:en") or tags.get("name")
    if not name:
        return None
    lat = el.get("lat") or el.get("center", {}).get("lat")
    lon = el.get("lon") or el.get("center", {}).get("lon")
    city = _first(tags, "addr:city", "addr:town", "addr:village", "addr:district")
    address = ", ".join(tags[k] for k in ("addr:housenumber", "addr:street", "addr:place",
                                           "addr:suburb", "addr:city", "addr:district",
                                           "addr:postcode") if tags.get(k)) or tags.get("addr:full")
    osm_id = f"{el['type']}/{el['id']}"
    return {
        "id": f"osm:{osm_id}", "source": "openstreetmap", "name": name.strip(),
        "kind": kind_for(name, tags), "state": state, "city": city, "address": address,
        "postcode": tags.get("addr:postcode"), "lat": lat, "lon": lon,
        "website": _first(tags, "website", "contact:website", "url"),
        "phone": _first(tags, "phone", "contact:phone", "contact:mobile"),
        "email": _first(tags, "email", "contact:email"),
        "whatsapp": _first(tags, "contact:whatsapp"),
        "instagram": _first(tags, "contact:instagram"),
        "facebook": _first(tags, "contact:facebook", "facebook"),
        "youtube": _first(tags, "contact:youtube"),
        "opening_hours": tags.get("opening_hours"),
        "rating": None, "rating_count": None,
        "source_url": f"https://www.openstreetmap.org/{osm_id}",
        "license": "ODbL - (c) OpenStreetMap contributors",
        "contact_from": "openstreetmap", "fetched_at": fetched_at,
    }


def fetch_osm(state):
    iso = STATES[state]
    print(f"[centers] OpenStreetMap: asking for {state} ({iso}) ... (can take 1-3 minutes)")
    try:
        r = polite_post(OVERPASS_URL, data={"data": overpass_query(iso)})
    except requests.RequestException as e:
        print(f"[centers]   could not reach Overpass: {e}")
        return []
    if r.status_code != 200:
        print(f"[centers]   Overpass answered HTTP {r.status_code}: {r.text[:200]}")
        return []
    data = r.json()
    save_json(RAW_CENTERS_DIR / f"osm_{iso}.json", data)
    fetched_at = _now()
    rows = [row for el in data.get("elements", []) if (row := osm_row(el, state, fetched_at))]
    print(f"[centers]   found {len(rows)} places in {state}")
    return rows


# ---------------------------------------------------------------- centre websites
def _clean_url(u):
    return html.unescape(u).rstrip("/\"'").split("?")[0] if "whatsapp" not in u else html.unescape(u)


def links_from_page(page_html, base_url):
    found = {}
    for key, pattern in SOCIAL_PATTERNS.items():
        m = re.search(pattern, page_html)
        if m:
            found[key] = _clean_url(m.group(0))
    tel = re.search(r'href=["\']tel:([+0-9 ()\-]{8,20})', page_html)
    if tel:
        found["phone"] = tel.group(1).strip()
    mail = re.search(r'href=["\']mailto:([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})', page_html)
    if mail:
        found["email"] = mail.group(1)
    contact = re.search(r'href=["\']([^"\']*contact[^"\']*)["\']', page_html, re.I)
    if contact:
        found["_contact_page"] = urljoin(base_url, contact.group(1))
    return found


def _fetch_page(url):
    allowed = robots_allows(url)
    if allowed is False:
        return None, "robots.txt says no"
    try:
        r = polite_get(url, timeout=20)
    except requests.RequestException as e:
        return None, f"unreachable ({type(e).__name__})"
    if r.status_code != 200 or "html" not in r.headers.get("Content-Type", ""):
        return None, f"HTTP {r.status_code}"
    return r.text, None


def enrich_from_website(row):
    """Fill missing contact fields from links the centre publishes on its own site."""
    url = row["website"]
    if not url.startswith("http"):
        url = "https://" + url
    page, problem = _fetch_page(url)
    if page is None:
        return problem
    found = links_from_page(page, url)
    contact_url = found.pop("_contact_page", None)
    if contact_url and urlparse(contact_url).netloc == urlparse(url).netloc and \
            not (found.get("phone") and found.get("email")):
        contact_page, _ = _fetch_page(contact_url)
        if contact_page:
            more = links_from_page(contact_page, contact_url)
            more.pop("_contact_page", None)
            for k, v in more.items():
                found.setdefault(k, v)
    added = [k for k, v in found.items() if v and not row.get(k)]
    for k in added:
        row[k] = found[k]
    if added:
        row["contact_from"] = f"{row['contact_from']}+website"
    return f"added {', '.join(added)}" if added else "nothing new"


# ---------------------------------------------------------------- Google Places (optional)
def fetch_google(state, per_query):
    key = os.environ.get("GOOGLE_PLACES_API_KEY")
    if not key:
        return []
    fields = ",".join("places." + f for f in (
        "id", "displayName", "formattedAddress", "location", "nationalPhoneNumber",
        "websiteUri", "rating", "userRatingCount", "googleMapsUri"))
    rows, fetched_at = [], _now()
    for words in ("ashram", "yoga retreat centre", "vipassana meditation centre"):
        query = f"{words} in {state}, India"
        try:
            r = polite_post(PLACES_URL, json_body={"textQuery": query, "pageSize": per_query,
                                                   "regionCode": "IN"},
                            headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields}, timeout=30)
        except requests.RequestException as e:
            print(f"[centers] Google Places unreachable: {e}")
            return rows
        if r.status_code != 200:
            print(f"[centers] Google Places HTTP {r.status_code}: {r.text[:200]}")
            return rows
        for p in r.json().get("places", []):
            name = p.get("displayName", {}).get("text")
            rows.append({
                "id": f"google:{p['id']}", "source": "google_places", "name": name,
                "kind": kind_for(name, {}), "state": state, "city": None,
                "address": p.get("formattedAddress"), "postcode": None,
                "lat": p.get("location", {}).get("latitude"),
                "lon": p.get("location", {}).get("longitude"),
                "website": p.get("websiteUri"), "phone": p.get("nationalPhoneNumber"),
                "email": None, "whatsapp": None, "instagram": None, "facebook": None,
                "youtube": None, "opening_hours": None, "rating": p.get("rating"),
                "rating_count": p.get("userRatingCount"), "source_url": p.get("googleMapsUri"),
                "license": "Google Maps Platform terms - keep place ID only, refresh details",
                "contact_from": "google_places", "fetched_at": fetched_at,
            })
    print(f"[centers] Google Places: {len(rows)} places in {state}")
    return rows


# ---------------------------------------------------------------- save + export
def _norm(name):
    name = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    return re.sub(r"\b(the|sri|shri|shree|centre|center|international)\b|\s+", "", name)


def merge_duplicates(rows):
    """One row per centre: same cleaned name within about 1 km counts as the same place."""
    groups = defaultdict(list)
    for r in rows:
        lat, lon = r["lat"] or 0, r["lon"] or 0
        groups[(_norm(r["name"]), round(lat, 2), round(lon, 2))].append(r)
    merged = []
    for same in groups.values():
        base = dict(same[0])
        for other in same[1:]:
            for k, v in other.items():
                if v not in (None, "") and base.get(k) in (None, ""):
                    base[k] = v
        base["source"] = "+".join(sorted({r["source"] for r in same}))
        merged.append(base)
    return merged


def save(rows):
    con = sqlite3.connect(DB_FILE)
    con.executescript(SCHEMA)
    con.executemany(f"INSERT OR REPLACE INTO centers VALUES ({','.join('?' * len(COLUMNS))})",
                    [[r.get(c) for c in COLUMNS] for r in rows])
    con.commit()
    all_rows = [dict(zip(COLUMNS, rec)) for rec in con.execute(
        f"SELECT {','.join(COLUMNS)} FROM centers ORDER BY state, kind, name")]
    con.close()
    return all_rows


def export(all_rows):
    merged = merge_duplicates(all_rows)
    csv_file = OUTPUT_DIR / "centers.csv"
    # utf-8-sig so Excel on Windows shows Hindi/Malayalam names correctly
    with open(csv_file, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(merged)

    by_state_kind = Counter((r["state"], r["kind"]) for r in merged)
    states = sorted({r["state"] for r in merged})
    kinds = [k for k, _ in KINDS] + ["other"]
    lines = ["# Ashram and wellness centres", "",
             f"{len(merged)} centres after merging duplicates. Data: (c) OpenStreetMap "
             "contributors (ODbL), the centres' own websites, and Google Places if a key was set.",
             "", "## Centres by state and type", "",
             "| State | " + " | ".join(kinds) + " | Total |",
             "|---" * (len(kinds) + 2) + "|"]
    for s in states:
        counts = [by_state_kind[(s, k)] for k in kinds]
        lines.append(f"| {s} | " + " | ".join(map(str, counts)) + f" | {sum(counts)} |")
    lines += ["", "## How many centres publish each contact", "", "| Contact | Centres | Share |",
              "|---|---|---|"]
    for field in ("website", "phone", "email", "instagram", "facebook", "youtube", "whatsapp"):
        n = sum(1 for r in merged if r.get(field))
        lines.append(f"| {field} | {n} | {n / max(len(merged), 1):.0%} |")
    rated = sorted((r for r in merged if r.get("rating_count")),
                   key=lambda r: r["rating_count"], reverse=True)[:15]
    if rated:
        lines += ["", "## Most reviewed (Google Places)", "", "| Centre | State | Rating | Reviews |",
                  "|---|---|---|---|"]
        lines += [f"| {r['name']} | {r['state']} | {r['rating']} | {r['rating_count']} |"
                  for r in rated]
    report = OUTPUT_DIR / "centers_report.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_file, report, len(merged)


def run(states=None, pilot=True, enrich=None, use_google=True):
    ensure_dirs()
    RAW_CENTERS_DIR.mkdir(parents=True, exist_ok=True)
    states = states or (PILOT_STATES if pilot else FULL_STATES)
    enrich = (10 if pilot else 200) if enrich is None else enrich
    rows = []
    for state in states:
        rows += fetch_osm(state)
        if use_google:
            rows += fetch_google(state, per_query=5 if pilot else 20)

    todo = [r for r in rows if r.get("website") and
            not all(r.get(k) for k in ("phone", "instagram", "facebook"))][:enrich]
    if todo:
        print(f"[centers] Checking {len(todo)} centre websites for their published contacts ...")
    for r in todo:
        print(f"[centers]   {r['name'][:45]:45} {enrich_from_website(r)}")

    all_rows = save(rows)
    csv_file, report, n = export(all_rows)
    print(f"[centers] Saved {len(rows)} rows this run; {n} centres in total.\n"
          f"[centers] Database table 'centers': {DB_FILE}\n[centers] Spreadsheet: {csv_file}\n"
          f"[centers] Summary: {report}")
    return csv_file


if __name__ == "__main__":
    run()
