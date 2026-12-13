"""
Starter project: scrape books, clean the data, save it, and draw a chart.

The website we use is https://books.toscrape.com
It is a fake bookshop made for people who are learning web scraping,
so it is safe and allowed to scrape it.

The program does four steps:
    1. SCRAPE  - download the web pages and pull out each book's details
    2. CLEAN   - turn the raw text into tidy numbers with pandas
    3. SAVE    - write the table to a CSV file (opens in Excel)
    4. CHART   - draw a picture of the data with matplotlib

Run it with:
    python scrape_books.py
"""

# ---------------------------------------------------------------------------
# Imports: other people's code that we use in this program.
# ---------------------------------------------------------------------------
import time  # lets us pause between page downloads (polite scraping)
from pathlib import Path  # makes working with folders and files easy
from urllib.parse import urljoin  # joins a base web address with a link

import requests  # downloads web pages
from bs4 import BeautifulSoup  # reads HTML and lets us find things in it
import pandas as pd  # works with tables of data (like Excel in Python)
import matplotlib

matplotlib.use("Agg")  # draw charts straight to a file, no pop-up window needed
import matplotlib.pyplot as plt  # draws charts


# ---------------------------------------------------------------------------
# Settings: change these to experiment.
# ---------------------------------------------------------------------------
START_URL = "https://books.toscrape.com/catalogue/page-1.html"

# The site has 50 pages (1,000 books). Start small so it runs fast.
# Set this to 50 to get every book.
MAX_PAGES = 5

# Seconds to wait between pages, so we don't overload the website.
DELAY_SECONDS = 1

# All results go into this folder.
OUTPUT_FOLDER = Path("output")

# The site shows ratings as words. This turns the word into a number.
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


# ---------------------------------------------------------------------------
# Step 1: SCRAPE
# ---------------------------------------------------------------------------
def download_page(url):
    """Download one web page and return its HTML as text."""
    # A "User-Agent" tells the website who is visiting. It's polite to set one.
    headers = {"User-Agent": "Mozilla/5.0 (learning-python-scraper)"}
    response = requests.get(url, headers=headers, timeout=30)

    # Stop with a clear error if the page didn't load (for example, a 404).
    response.raise_for_status()

    # The site uses UTF-8 text. Saying so makes the £ sign come out right.
    response.encoding = "utf-8"
    return response.text


def parse_books(html):
    """
    Find every book on one page and return a list of dictionaries.
    Each dictionary is one book, for example:
        {"title": "...", "price": "£51.77", "rating": "Three", "availability": "In stock"}
    """
    soup = BeautifulSoup(html, "html.parser")
    books = []

    # On this site, each book sits inside <article class="product_pod">.
    for card in soup.select("article.product_pod"):
        # The full title is stored in the "title" attribute of the link.
        title = card.h3.a["title"]

        # The price looks like "£51.77".
        price = card.select_one("p.price_color").get_text(strip=True)

        # The rating is hidden in the class name, e.g. class="star-rating Three".
        rating_tag = card.select_one("p.star-rating")
        rating_word = [c for c in rating_tag["class"] if c != "star-rating"][0]

        # Availability text, e.g. "In stock".
        availability = card.select_one("p.availability").get_text(strip=True)

        books.append(
            {
                "title": title,
                "price": price,
                "rating": rating_word,
                "availability": availability,
            }
        )

    return books, soup


def find_next_page(soup, current_url):
    """Return the address of the next page, or None if this is the last page."""
    next_link = soup.select_one("li.next > a")
    if next_link is None:
        return None
    # The link is short (like "page-2.html"), so join it to the current address.
    return urljoin(current_url, next_link["href"])


def scrape_books(start_url, max_pages):
    """Go through the pages one by one and collect every book."""
    all_books = []
    url = start_url
    page_number = 1

    while url and page_number <= max_pages:
        print(f"Downloading page {page_number}: {url}")
        html = download_page(url)
        books, soup = parse_books(html)
        all_books.extend(books)
        print(f"  found {len(books)} books")

        url = find_next_page(soup, url)
        page_number += 1
        if url:
            time.sleep(DELAY_SECONDS)  # be polite: wait before the next page

    return all_books


# ---------------------------------------------------------------------------
# Step 2: CLEAN
# ---------------------------------------------------------------------------
def clean_data(raw_books):
    """Turn the list of books into a tidy pandas table (a "DataFrame")."""
    df = pd.DataFrame(raw_books)

    # "£51.77" -> 51.77  (remove everything that isn't a digit or a dot)
    df["price"] = df["price"].str.replace(r"[^0-9.]", "", regex=True).astype(float)

    # "Three" -> 3
    df["rating"] = df["rating"].map(RATING_WORDS)

    # "In stock" -> True
    df["in_stock"] = df["availability"].str.contains("In stock")
    df = df.drop(columns=["availability"])

    # Remove any exact duplicates, just in case.
    df = df.drop_duplicates()

    return df


# ---------------------------------------------------------------------------
# Step 3: SAVE
# ---------------------------------------------------------------------------
def save_csv(df, folder):
    """Save the table as a CSV file and return where it was saved."""
    folder.mkdir(exist_ok=True)  # create the folder if it isn't there yet
    path = folder / "books.csv"
    # "utf-8-sig" helps Excel on Windows open the file with the right letters.
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return path


# ---------------------------------------------------------------------------
# Step 4: CHART
# ---------------------------------------------------------------------------
def make_chart(df, folder):
    """Draw a bar chart of the average price for each star rating."""
    folder.mkdir(exist_ok=True)

    # Group the books by rating and take the average price of each group.
    avg_price = df.groupby("rating")["price"].mean().sort_index()

    fig, ax = plt.subplots(figsize=(8, 5))
    bars = ax.bar(avg_price.index.astype(str), avg_price.values, color="#4C72B0")

    # Write the value on top of each bar.
    ax.bar_label(bars, fmt="£%.2f", padding=3)

    ax.set_title(f"Average book price by star rating ({len(df)} books)")
    ax.set_xlabel("Star rating")
    ax.set_ylabel("Average price (£)")
    ax.spines[["top", "right"]].set_visible(False)  # cleaner look

    path = folder / "avg_price_by_rating.png"
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# Run everything
# ---------------------------------------------------------------------------
def main():
    print("Step 1: scraping books...")
    raw_books = scrape_books(START_URL, MAX_PAGES)

    print("\nStep 2: cleaning data...")
    df = clean_data(raw_books)
    print(df.head())  # show the first 5 rows

    print("\nQuick summary:")
    print(f"  Books:          {len(df)}")
    print(f"  Average price:  £{df['price'].mean():.2f}")
    print(f"  Cheapest book:  {df.loc[df['price'].idxmin(), 'title']}")
    print(f"  Priciest book:  {df.loc[df['price'].idxmax(), 'title']}")

    print("\nStep 3: saving CSV...")
    csv_path = save_csv(df, OUTPUT_FOLDER)
    print(f"  saved {csv_path}")

    print("\nStep 4: drawing chart...")
    chart_path = make_chart(df, OUTPUT_FOLDER)
    print(f"  saved {chart_path}")

    print("\nDone! Open the 'output' folder to see your results.")


# This line means: only run main() when you start this file directly.
if __name__ == "__main__":
    main()
