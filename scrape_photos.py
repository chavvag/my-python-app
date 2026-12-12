"""
Download the photos from a web page into a folder on your computer.

Default page: https://tourism.ap.gov.in/home (Andhra Pradesh Tourism)

WHY THIS USES A REAL BROWSER
----------------------------
Many modern websites (including this one) don't put their photos in the
page's HTML straight away. The page arrives almost empty, and then
JavaScript runs in your browser and loads the photos a moment later, often
only when you scroll down to them ("lazy loading").

A simple `requests.get()` only sees that first, almost empty page, so it
finds few or no photos. Instead, this script uses Playwright, which opens a
real (hidden) Chrome browser, lets the JavaScript run, scrolls to the bottom
of the page, and keeps every picture the browser downloads along the way.

IMPORTANT: the photos on most websites are copyrighted. Downloading them
for your own learning or personal use is fine, but don't re-publish or
sell them without permission from the owner.

Run it with:
    python scrape_photos.py
or for a different page:
    python scrape_photos.py https://example.com/some-page
"""

import hashlib  # makes a short "fingerprint" of each photo to spot duplicates
import re  # tidies up file names
import sys  # reads the web address you type after the script name
from pathlib import Path
from urllib.parse import urlparse, unquote

from playwright.sync_api import sync_playwright


# ---------------------------------------------------------------------------
# Settings: change these to experiment.
# ---------------------------------------------------------------------------
DEFAULT_URL = "https://tourism.ap.gov.in/home"

# Photos are saved here.
OUTPUT_FOLDER = Path("output") / "photos"

# Skip tiny images (icons, logos, buttons). 20 KB is a good starting point.
# Lower it if you're missing photos, raise it if you get too many icons.
MIN_SIZE_KB = 20

# How many times to scroll down, and how long to wait after each scroll
# (in milliseconds), so lazy-loaded photos have time to appear.
SCROLL_STEPS = 15
SCROLL_PAUSE_MS = 800

# Picture types we keep, and the file ending to use for each.
EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
}


def safe_file_name(url, content_type):
    """Make a tidy file name from a photo's web address."""
    # Take the last part of the address, e.g. ".../images/beach.jpg" -> "beach.jpg"
    name = unquote(Path(urlparse(url).path).name) or "photo"
    stem = Path(name).stem
    # Keep only letters, numbers, dashes and underscores.
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:60] or "photo"
    return stem + EXTENSIONS[content_type]


def collect_photos(url):
    """
    Open the page in a hidden browser, scroll through it, and return a list of
    (photo_address, content_type, photo_bytes) for every picture it loaded.
    """
    seen_responses = []

    with sync_playwright() as p:
        browser = p.chromium.launch()  # hidden Chrome browser
        page = browser.new_page(viewport={"width": 1366, "height": 900})

        # Every time the browser receives a file, check if it's a picture.
        def remember_if_image(response):
            if response.request.resource_type == "image" and response.ok:
                seen_responses.append(response)

        page.on("response", remember_if_image)

        print(f"Opening {url} ...")
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        # Wait until the page stops loading things (or 15 seconds, whichever first).
        try:
            page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:
            pass  # some sites never go fully quiet; that's OK

        # Scroll down bit by bit so lazy-loaded photos get loaded.
        print("Scrolling through the page to load all photos...")
        for _ in range(SCROLL_STEPS):
            page.mouse.wheel(0, 900)
            page.wait_for_timeout(SCROLL_PAUSE_MS)

        # Read the bytes of each picture while the browser is still open.
        photos = []
        for response in seen_responses:
            content_type = response.headers.get("content-type", "").split(";")[0].strip()
            if content_type not in EXTENSIONS:
                continue  # skip SVG icons and anything that isn't a photo
            try:
                data = response.body()
            except Exception:
                continue  # the browser threw this one away already
            photos.append((response.url, content_type, data))

        browser.close()

    return photos


def save_photos(photos, folder):
    """Save the photos, skipping tiny ones and duplicates. Return how many were saved."""
    folder.mkdir(parents=True, exist_ok=True)
    fingerprints = set()
    used_names = set()
    saved = 0

    for photo_url, content_type, data in photos:
        if len(data) < MIN_SIZE_KB * 1024:
            continue  # too small, probably an icon

        fingerprint = hashlib.md5(data).hexdigest()
        if fingerprint in fingerprints:
            continue  # exact same picture already saved
        fingerprints.add(fingerprint)

        # If two different photos have the same name, add a number: beach_2.jpg
        name = safe_file_name(photo_url, content_type)
        stem, ext = Path(name).stem, Path(name).suffix
        counter = 2
        while name.lower() in used_names:
            name = f"{stem}_{counter}{ext}"
            counter += 1
        used_names.add(name.lower())

        (folder / name).write_bytes(data)
        saved += 1
        print(f"  saved {name}  ({len(data) // 1024} KB)")

    return saved


def main():
    # Use the address typed after the script name, or the default one.
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL

    photos = collect_photos(url)
    print(f"\nThe browser loaded {len(photos)} pictures. Saving the photos...")
    saved = save_photos(photos, OUTPUT_FOLDER)

    print(f"\nDone! Saved {saved} photos to the '{OUTPUT_FOLDER}' folder.")
    if saved == 0:
        print("No photos saved. Try lowering MIN_SIZE_KB at the top of this file.")
    print("Reminder: these photos belong to the website owner. Personal use only.")


if __name__ == "__main__":
    main()
