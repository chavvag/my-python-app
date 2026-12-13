# my-python-app

A beginner-friendly Python project for **web scraping and data handling**.

It visits [books.toscrape.com](https://books.toscrape.com) (a practice website made for learning scraping), collects each book's **title, price, star rating and stock status**, cleans the data with **pandas**, saves it to a **CSV file**, and draws a **chart** with **matplotlib**.

## What's in this folder

| File | What it is |
|------|------------|
| `scrape_books.py` | The program. Read it top to bottom: every step has comments. |
| `scrape_photos.py` | Downloads the photos from a web page (default: the AP Tourism home page) into `output/photos`. |
| `scrape_india_schools.py` | Collects freely licensed photos of government schools in India from Wikimedia Commons (with author and licence credits), and optionally school statistics from data.gov.in. |
| `requirements.txt` | The list of Python libraries the program needs. |
| `output/` | Created when you run the program. Holds `books.csv` and `avg_price_by_rating.png`. |

---

## How to run it on Windows (step by step)

### 1. Install Python (one time only)

1. Go to <https://www.python.org/downloads/> and click the big yellow **Download Python** button.
2. Open the file you downloaded.
3. **Important:** on the first screen, tick the box **"Add python.exe to PATH"**, then click **Install Now**.
4. Check it worked: press the **Windows key**, type `cmd`, press **Enter** to open Command Prompt, then type:

   ```
   python --version
   ```

   You should see something like `Python 3.13.1`. If it says "not recognized", re-run the installer and make sure you tick "Add python.exe to PATH".

### 2. Get this code onto your computer

**Easy way (no Git needed):** on the GitHub page for this repository, click the green **Code** button, then **Download ZIP**. Right-click the ZIP in your Downloads folder, choose **Extract All**, and remember where the folder went.

**Git way (if you have Git installed):**

```
git clone https://github.com/chavvag/my-python-app.git
```

### 3. Open Command Prompt inside the project folder

Open the project folder in File Explorer, click in the address bar at the top, type `cmd`, and press **Enter**. A Command Prompt opens already inside the folder.

### 4. Create a virtual environment (recommended)

A virtual environment is a private box for this project's libraries, so they don't clash with other projects.

```
python -m venv venv
venv\Scripts\activate
```

You'll see `(venv)` at the start of the line. Do the `activate` line again each time you open a new Command Prompt for this project.

### 5. Install the libraries

```
pip install -r requirements.txt
```

### 6. Run the program

```
python scrape_books.py
```

You'll see it download 5 pages (100 books), print a summary, and save the results.

### 7. Look at the results

Open the new **`output`** folder:

- `books.csv` opens in Excel and contains one row per book.
- `avg_price_by_rating.png` is a bar chart of the average price for each star rating.

---

## Indian government school data and photos (`scrape_india_schools.py`)

This script only uses sources that **allow reuse**:

- **Photos: [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:Government_Schools_in_India).** Every photo has a free licence (such as CC BY-SA 4.0). The script uses Commons' official API, keeps only freely licensed photos, and saves `photo_credits.csv` with each photo's author and licence. If you share a photo, credit the author and licence.
- **School statistics: [data.gov.in](https://data.gov.in)**, the Government of India's open data portal, published under the *Government Open Data License - India*. This part is optional and needs a free API key.

**Run it:**

```
python scrape_india_schools.py
```

You get `output\india_schools\photos\` (30 photos) and `output\india_schools\photo_credits.csv`.

**To also download school statistics from data.gov.in:**

1. Sign up for free at <https://data.gov.in> and open **My Account**, where your **API key** is shown.
2. Search the site for a school dataset, for example *"State/UT-wise Number of Schools"* (UDISE+ data).
3. On the dataset's page, click the **API** button. The address shown contains the dataset ID, a long code like `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx` after `/resource/`.
4. Open `scrape_india_schools.py`, paste the key into `DATA_GOV_IN_API_KEY` and the ID into `DATA_GOV_IN_RESOURCE_ID`, and run it again. The data is saved as `data_gov_in_schools.csv`.

To get photos of something else, change the category names in `COMMONS_CATEGORIES` at the top of the file (copy them from the Commons website).

---

## Download photos from a web page (`scrape_photos.py`)

This script downloads the photos from <https://tourism.ap.gov.in/home> (or any page you choose) into `output\photos`.

**Why it opens a hidden browser:** many websites load their photos with JavaScript a moment *after* the page opens, and only when you scroll down to them. A plain download of the page would miss them. So this script uses **Playwright**, which opens a hidden Chrome window, scrolls to the bottom, and keeps every photo the browser loads.

**One-time setup** (in Command Prompt, with `(venv)` showing):

```
pip install -r requirements.txt
playwright install chromium
```

The second line downloads the hidden browser Playwright uses (about 150 MB).

**Run it:**

```
python scrape_photos.py
```

Or for a different page:

```
python scrape_photos.py https://example.com/some-page
```

Then open the `output\photos` folder to see the pictures.

**Tips:** tiny images like icons and logos are skipped. If photos are missing, lower `MIN_SIZE_KB` near the top of `scrape_photos.py`. If you get icons you don't want, raise it.

> **Copyright:** photos on websites belong to their owners. Downloading them for learning or personal use is fine, but don't re-post, publish or sell them without permission.

---

## Things to try next

1. **Get all 1,000 books:** open `scrape_books.py` and change `MAX_PAGES = 5` to `MAX_PAGES = 50`.
2. **Ask new questions with pandas:** for example, the 10 cheapest 5-star books:
   ```python
   df[df["rating"] == 5].sort_values("price").head(10)
   ```
3. **Make a different chart:** try a histogram of prices with `df["price"].plot.hist(bins=20)`.
4. **Scrape more details:** each book has its own page with a description and UPC code. Follow the link in each `article.product_pod` to collect them.

## Common problems

| Problem | Fix |
|---------|-----|
| `'python' is not recognized` | Python isn't on PATH. Re-run the installer and tick **Add python.exe to PATH**. |
| `No module named 'requests'` (or pandas, etc.) | Run `pip install -r requirements.txt` (with `(venv)` showing). |
| `venv\Scripts\activate` gives a red error in PowerShell | Use **Command Prompt** (`cmd`) instead, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once in PowerShell. |
| `Executable doesn't exist` when running `scrape_photos.py` | Run `playwright install chromium` once. |
| Connection errors | Check your internet connection and that <https://books.toscrape.com> opens in your browser. |

## A note on scraping responsibly

Only scrape sites that allow it, keep a delay between requests (this program waits 1 second per page), and check a site's `robots.txt` and terms of use first. books.toscrape.com exists for practice, so it's a safe place to learn.
