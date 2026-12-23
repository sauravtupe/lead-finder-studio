"""
email_scraper.py — command-line interface.

Thin wrapper around scraper.py (shared with the web app, app.py). Reads a
CSV/Excel file of leads, scrapes emails concurrently, and writes the results
back out with an "email" column filled in.

Usage:
    python email_scraper.py                       # defaults to leads.csv
    python email_scraper.py "my leads (1).xlsx"   # quote names with spaces

Dependencies: see requirements.txt
"""

import os
import sys

import scraper

DEFAULT_INPUT = "leads.csv"


def main():
    input_file = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_INPUT

    if not os.path.exists(input_file):
        sys.exit(f"Error: '{input_file}' not found in the current directory.")

    try:
        df = scraper.read_table(input_file)
    except Exception as exc:
        sys.exit(f"Error: could not read '{input_file}': {exc}")

    website_col = scraper.find_column(df, scraper.WEBSITE_COLUMN)
    if website_col is None:
        sys.exit(
            f"Error: required 'website' column is missing. "
            f"Found columns: {list(df.columns)}"
        )

    base, ext = os.path.splitext(input_file)
    output_file = f"{base}_with_emails{ext}"

    total = len(df)

    def progress(done, _total, _result):
        print(f"Processed {done}/{total}", end="\r", flush=True)

    results = scraper.scrape_dataframe(df, website_col, progress=progress)

    email_col = scraper.find_column(df, scraper.EMAIL_COLUMN) or scraper.EMAIL_COLUMN
    df[email_col] = results
    scraper.write_table(df, output_file)

    found = sum(scraper.is_success(r) for r in results)
    print(f"\nDone. {found}/{total} emails found. Saved to '{output_file}'.")


if __name__ == "__main__":
    main()
