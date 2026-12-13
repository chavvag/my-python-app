# Wellness audience research agents

Four small Python "agents" that help you understand who might come to your
**yoga, meditation, silent sadhana and retreat events** in India.

| Step | Agent | File | What it does |
|---|---|---|---|
| 1 | Research | `agents/research_agent.py` | Picks the search words and checks which sources are allowed (official API, robots.txt, reachable, key present). Writes `data/sources.json`. |
| 2 | Scraper | `agents/scraper_agent.py` | Collects a small batch from each allowed source (YouTube, Reddit, Google Trends, Wikimedia Commons). Writes `data/raw/*.json`. |
| 3 | Data | `agents/data_agent.py` | Cleans the text, removes duplicates, hides author names, tags topics and Indian places, saves everything to `data/audience.db` (SQLite). |
| 4 | Analysis | `agents/analysis_agent.py` | Counts needs (stress, beginner, price, weekend...), places and top regions, and (optionally) asks Claude for audience personas. Writes `output/audience_report.md`. |

`main.py` runs them in that order.

## Run it on your Windows laptop

1. Open **PowerShell** in the project folder.
2. Install the libraries (one time):
   ```powershell
   py -m pip install -r requirements.txt
   ```
3. Add the keys you have (each is optional; a source without its key is just skipped).
   These lines last until you close PowerShell:
   ```powershell
   $env:YOUTUBE_API_KEY = "paste-your-key"        # free: Google Cloud Console > APIs > YouTube Data API v3 > Credentials
   $env:REDDIT_CLIENT_ID = "paste-id"             # free: reddit.com/prefs/apps > create app > type "script"
   $env:REDDIT_CLIENT_SECRET = "paste-secret"
   $env:ANTHROPIC_API_KEY = "paste-your-key"      # optional, for the Claude audience summary
   ```
4. Run the tiny pilot (a few rows per source, about 1-2 minutes):
   ```powershell
   py main.py
   ```
5. Open `output\audience_report.md` to read the results.

When the pilot looks good, run `py main.py --full` for a bigger batch, or
`py main.py --no-ai` to skip the Claude call.

## Cost of one pilot run

* YouTube: about 450 of your 10,000 free daily quota units.
* Reddit, Google Trends, Wikimedia Commons: free.
* Claude summary: one request with about 3,000 input tokens and up to 1,000
  output tokens on `claude-opus-5-5` at low effort, so a few US cents.

## Rules the agents follow

* Official APIs first; no logging in, no paywalls, no private groups.
* robots.txt is checked for any web page source; reddit.com blocks bots,
  so Reddit is used only through its official API.
* A pause of 1.5 seconds between requests, small batches.
* Author names are replaced with an anonymous code before saving.
* Reddit's Data API terms allow personal research; using Reddit data for a
  commercial product needs Reddit's permission. Google Trends has no official
  API (pytrends is unofficial), so keep its use small and occasional.
