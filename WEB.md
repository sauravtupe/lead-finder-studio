# Email Scraper

Upload a CSV or Excel file of business leads, and the app visits each website,
scrapes the best contact email, and splits the results into **Successful**
(email found) and **Unsuccessful** (no website / unreachable / no email) — each
downloadable as its own file.

There are two ways to use it: a **web app** (drag-and-drop UI) and a **CLI**.

## Requirements

- Python 3.10+
- Install dependencies:

```bash
pip install -r requirements.txt
```

## Web app (recommended)

```bash
uvicorn app:app --reload
```

Then open <http://127.0.0.1:8000> in your browser:

1. Drag & drop (or browse to) a `.csv` / `.xlsx` / `.xls` file.
2. Click **Start scraping** and watch the live progress.
3. On the results screen, download the **Successful** and **Unsuccessful** files.

The uploaded file must contain a **`website`** column (matched case-insensitively).
Output files keep the same format as the upload and preserve all original columns,
adding an `Email` column and (for the unsuccessful file) a `Status` column
explaining why each row failed.

## Command line

```bash
python email_scraper.py "maps_leads_mumbai_real_estate (1).xlsx"
```

Writes `<name>_with_emails.<ext>` next to the input file.

## How it works

For each row's website it fetches the homepage and any linked **Contact** page,
extracts emails via regex, filters out image filenames and template placeholders,
and prefers `info@` / `contact@` / `hello@` addresses. Sites are scraped
concurrently (`ThreadPoolExecutor`) so large files finish in well under the old
sequential time.

Shared scraping logic lives in `scraper.py`; both `app.py` (web) and
`email_scraper.py` (CLI) import from it.

## Notes on hosting

This needs a **Python server** — it cannot run on GitHub Pages (static only),
because the browser can't fetch arbitrary third-party sites itself. Run it
locally, or deploy to a Python host (Render / Railway / Fly.io / a VPS). Cloud
IPs are more likely to be rate-limited or blocked by target sites than your home
connection.

## Files

| File | Purpose |
|------|---------|
| `scraper.py` | Shared scraping + table logic |
| `app.py` | FastAPI web backend |
| `email_scraper.py` | CLI |
| `static/` | Frontend (HTML, CSS, JS) |
| `requirements.txt` | Dependencies |
