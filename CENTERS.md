# Ashram and wellness centre database

Two more agents that build a list of **ashrams, yoga studios, meditation /
Vipassana centres and retreat centres** in India, and show **what they sell
and how they run it**. Use it to find partners or venues for your retreats,
and to price and plan your own programmes.

| Step | Agent | File | What it does |
|---|---|---|---|
| 1 | Centers | `agents/centers_agent.py` | Finds centres in the chosen states on OpenStreetMap (free, no key). Adds the public business contacts each centre publishes on its own website: phone, email, Instagram, Facebook, YouTube, WhatsApp business link. Optional: Google Places adds rating and review count. |
| 2 | Programs | `agents/programs_agent.py` | Reads each centre's own programme / price pages: package name, duration, price, what is included, residential or day, online or in person, batch size, start dates, how people book. Also records public size signals such as "10,000+ students trained", Google review count and YouTube subscribers. |

`centers.py` runs both. Everything is saved in `data\audience.db` (tables
`centers`, `center_programs`, `center_signals`) and in the `output` folder:

* `centers.csv` - one row per centre (opens in Excel)
* `programs.csv` - one row per package / programme
* `center_signals.csv` - size signals per centre
* `centers_report.md`, `programs_report.md` - short summaries

## Run it on your Windows laptop

1. Open **PowerShell** in the project folder and get the latest code:
   ```powershell
   git pull
   ```
2. Install the libraries (one time, or again after this update):
   ```powershell
   python -m pip install -r requirements.txt
   ```
3. Run the small pilot (Uttarakhand and Kerala, about 8 websites, around 5 minutes):
   ```powershell
   python centers.py
   ```
4. Open `output\centers.csv` and `output\programs.csv` in Excel.

Other ways to run it:

```powershell
python centers.py --states "Andhra Pradesh" Goa   # pick your own states
python centers.py --full                          # 10 wellness states, up to 150 websites
python centers.py --skip-programs                 # only the centre list
```

Optional keys (set them in the same PowerShell window before running):

```powershell
$env:GOOGLE_PLACES_API_KEY = "paste-your-key"   # adds Google rating + review count + phone
$env:YOUTUBE_API_KEY = "paste-your-key"         # adds YouTube subscriber counts
```

Google Places is a paid API with a free monthly allowance; the pilot makes
about 6 requests. Check the current price in Google Cloud Console before a
`--full` run.

## What it does NOT collect, and why

It only collects what a **centre publishes about itself**. It never collects
the names, phone numbers, WhatsApp numbers, addresses or social profiles of
**customers or visitors**, and it does not read reviews or follower lists.
That data is personal data under India's DPDP Act 2023, and scraping it
breaks Instagram's, Facebook's and Google's terms (accounts and numbers get
banned). "Customer numbers" here means public totals only: review counts,
subscribers, stated batch sizes and claims like "10,000 students trained".

To get real customer contacts, collect them with consent: a sign-up form for
your retreat, ads aimed at the audience the other agents found, and a
WhatsApp Business opt-in.

## Rules the agents follow

* OpenStreetMap through the official Overpass API. Data is open (ODbL): if
  you publish it, credit "(c) OpenStreetMap contributors".
* Centre websites: robots.txt is checked first, only pages on the centre's
  own site, at most a few pages each, 1.5 seconds between requests.
* No Instagram, Facebook or Google Maps pages are scraped. Social links are
  only taken from the centre's own website or OpenStreetMap.
* Google Places terms allow keeping only the place ID long-term, so re-run
  the lookup instead of storing those details for months.
* Prices and durations are found automatically from page text, so check a
  few rows against the website before relying on them.
