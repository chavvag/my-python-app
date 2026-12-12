"""
Collect DATA and PHOTOS about government schools in India from open sources
that allow reuse.

PART 1 - PHOTOS (Wikimedia Commons)
    https://commons.wikimedia.org is a free media library. Every photo there
    has a free licence (for example CC BY-SA or Public Domain) chosen by the
    photographer. We use Commons' official API, which is meant for programs
    like this one, and we keep only photos with a free licence. We also save
    a CSV listing each photo's author and licence, because most free licences
    say you must credit the author if you share the photo.

PART 2 - SCHOOL NUMBERS (data.gov.in, optional)
    https://data.gov.in is the Government of India's Open Government Data
    portal. Its data is published under the Government Open Data License -
    India, which allows reuse. It has an official API that needs a free key.
    This part runs only if you put your key in DATA_GOV_IN_API_KEY below.
    How to get a key and a dataset ID is explained in the README.

Run it with:
    python scrape_india_schools.py
"""

import re
import time
from pathlib import Path
from urllib.parse import unquote

import requests
import pandas as pd


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
# Wikimedia Commons categories to collect photos from. Each category can have
# smaller categories inside it; CATEGORY_DEPTH says how many levels to go down.
COMMONS_CATEGORIES = [
    "Government Schools in India",
    "Main Gates of Government Schools in Punjab, India",
]
CATEGORY_DEPTH = 1
MAX_PHOTOS = 30

# Photos are saved at this width (in pixels) to keep downloads small.
PHOTO_WIDTH = 1024

# Only licences in this list are kept. These all allow free reuse.
FREE_LICENCE_STARTS = ("CC BY", "CC0", "Public domain", "PD", "GFDL")

# data.gov.in settings (Part 2). Leave the key empty to skip Part 2.
DATA_GOV_IN_API_KEY = ""
# The ID of the dataset. Find it on the dataset's page on data.gov.in under
# the "API" button. See the README.
DATA_GOV_IN_RESOURCE_ID = ""
DATA_GOV_IN_MAX_ROWS = 1000

OUTPUT_FOLDER = Path("output") / "india_schools"
PHOTO_FOLDER = OUTPUT_FOLDER / "photos"

# Wikimedia asks every program to say who it is, so they can contact the
# owner if something goes wrong. Put your own GitHub page or email here.
HEADERS = {"User-Agent": "learning-python-scraper/1.0 (educational project)"}

COMMONS_API = "https://commons.wikimedia.org/w/api.php"


# ---------------------------------------------------------------------------
# Helper: download politely, waiting and retrying if the site says "slow down"
# ---------------------------------------------------------------------------
def polite_get(url, params=None, tries=5):
    """Download a URL. If the site answers 429 ("too many requests"), wait and retry."""
    for attempt in range(1, tries + 1):
        response = requests.get(url, params=params, headers=HEADERS, timeout=60)
        if response.status_code != 429:
            response.raise_for_status()
            time.sleep(1)  # be polite: at most about one request per second
            return response
        # The site may tell us how long to wait; otherwise wait longer each time.
        wait = int(response.headers.get("Retry-After", 0) or 0) or 5 * attempt
        print(f"    the site asked us to slow down; waiting {wait} seconds...")
        time.sleep(wait)
    response.raise_for_status()


# ---------------------------------------------------------------------------
# Part 1: photos from Wikimedia Commons
# ---------------------------------------------------------------------------
def commons_request(params):
    """Ask the Commons API a question and return the answer as a dictionary."""
    params = {"action": "query", "format": "json", **params}
    return polite_get(COMMONS_API, params).json()


def list_categories(start_categories, depth):
    """Return the starting categories plus the smaller categories inside them."""
    found = list(start_categories)
    to_check = list(start_categories)
    for _ in range(depth):
        next_round = []
        for category in to_check:
            data = commons_request(
                {
                    "list": "categorymembers",
                    "cmtitle": f"Category:{category}",
                    "cmtype": "subcat",
                    "cmlimit": 100,
                }
            )
            for member in data["query"]["categorymembers"]:
                name = member["title"].removeprefix("Category:")
                if name not in found:
                    found.append(name)
                    next_round.append(name)
        to_check = next_round
    return found


def clean_html(text):
    """Commons sometimes returns names with HTML tags; remove them."""
    return re.sub(r"<[^>]+>", "", text or "").strip()


def photos_in_category(category):
    """Return details (address, author, licence, ...) for each photo in a category."""
    data = commons_request(
        {
            "generator": "categorymembers",
            "gcmtitle": f"Category:{category}",
            "gcmtype": "file",
            "gcmlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime",
            "iiurlwidth": PHOTO_WIDTH,
        }
    )
    photos = []
    for page in data.get("query", {}).get("pages", {}).values():
        info = page["imageinfo"][0]
        if info.get("mime") not in ("image/jpeg", "image/png"):
            continue  # skip videos, PDFs, drawings
        meta = info.get("extmetadata", {})

        def field(name):
            return clean_html(meta.get(name, {}).get("value", ""))

        photos.append(
            {
                "file": page["title"].removeprefix("File:"),
                "category": category,
                "description": field("ImageDescription")[:300],
                "author": field("Artist"),
                "licence": field("LicenseShortName"),
                "licence_url": field("LicenseUrl"),
                "date_taken": field("DateTimeOriginal")[:10],
                "latitude": field("GPSLatitude"),
                "longitude": field("GPSLongitude"),
                "photo_url": info.get("thumburl") or info["url"],
                "page_url": info["descriptionurl"],
            }
        )
    return photos


def is_free_licence(licence):
    return licence.startswith(FREE_LICENCE_STARTS)


def safe_name(text):
    stem = Path(unquote(text)).stem
    return re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:80]


def collect_commons_photos():
    print("Part 1: finding photos on Wikimedia Commons...")
    categories = list_categories(COMMONS_CATEGORIES, CATEGORY_DEPTH)
    print(f"  looking in {len(categories)} categories")

    rows = []
    seen = set()
    for category in categories:
        for photo in photos_in_category(category):
            if photo["file"] in seen or not is_free_licence(photo["licence"]):
                continue
            seen.add(photo["file"])
            rows.append(photo)
        if len(rows) >= MAX_PHOTOS:
            break
    rows = rows[:MAX_PHOTOS]

    print(f"  downloading {len(rows)} freely licensed photos...")
    PHOTO_FOLDER.mkdir(parents=True, exist_ok=True)
    for photo in rows:
        extension = ".png" if photo["photo_url"].lower().endswith(".png") else ".jpg"
        path = PHOTO_FOLDER / (safe_name(photo["file"]) + extension)
        path.write_bytes(polite_get(photo["photo_url"]).content)
        photo["saved_as"] = str(path)
        print(f"    {path.name}  ({photo['licence']})")

    # Save the list of photos with their authors and licences.
    df = pd.DataFrame(rows)
    csv_path = OUTPUT_FOLDER / "photo_credits.csv"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"  saved {csv_path}")
    return df


# ---------------------------------------------------------------------------
# Part 2: school numbers from data.gov.in (optional)
# ---------------------------------------------------------------------------
def download_data_gov_in(resource_id, api_key, max_rows):
    """Download a dataset from data.gov.in's official API, page by page."""
    url = f"https://api.data.gov.in/resource/{resource_id}"
    records = []
    offset = 0
    page_size = 100
    while offset < max_rows:
        params = {
            "api-key": api_key,
            "format": "json",
            "limit": page_size,
            "offset": offset,
        }
        page = polite_get(url, params).json().get("records", [])
        if not page:
            break  # no more rows
        records.extend(page)
        offset += page_size
    return pd.DataFrame(records[:max_rows])


def collect_data_gov_in():
    if not DATA_GOV_IN_API_KEY or not DATA_GOV_IN_RESOURCE_ID:
        print("\nPart 2: skipped (add your data.gov.in API key and dataset ID at the top of the file).")
        return None
    print("\nPart 2: downloading school data from data.gov.in...")
    df = download_data_gov_in(
        DATA_GOV_IN_RESOURCE_ID, DATA_GOV_IN_API_KEY, DATA_GOV_IN_MAX_ROWS
    )
    OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
    csv_path = OUTPUT_FOLDER / "data_gov_in_schools.csv"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    print(f"  got {len(df)} rows and {len(df.columns)} columns")
    print(df.head())
    print(f"  saved {csv_path}")
    return df


def main():
    photos = collect_commons_photos()
    print("\nPhotos by licence:")
    print(photos["licence"].value_counts().to_string())
    collect_data_gov_in()
    print(f"\nDone! Open the '{OUTPUT_FOLDER}' folder to see your results.")
    print("If you share any photo, credit its author and licence (see photo_credits.csv).")


if __name__ == "__main__":
    main()
