"""
scraper.py

Core email-scraping logic, shared by the CLI (email_scraper.py) and the web
app (app.py). Given a CSV/Excel table with a website column, it visits each
site's homepage (and a linked Contact page) and extracts the best email.

Result classification:
    "no website"    -> the row had no usable URL
    "scrape failed" -> the site could not be reached / parsed
    "not found"     -> the site loaded but no email was found
    <email>         -> a real email address was found (a "successful" row)
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
# Column names are matched case-insensitively, so "Website"/"website" both work.
WEBSITE_COLUMN = "website"
EMAIL_COLUMN = "email"
STATUS_COLUMN = "status"

TIMEOUT = 10
MAX_WORKERS = 10  # concurrent sites scraped at once

# Sentinel result strings (everything else is treated as a real email).
NO_WEBSITE = "no website"
SCRAPE_FAILED = "scrape failed"
NOT_FOUND = "not found"
NON_EMAIL_RESULTS = {NO_WEBSITE, SCRAPE_FAILED, NOT_FOUND}

# A realistic User-Agent reduces the number of sites that block the request.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
}

# Email regex.
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")

# Preferred local-parts, in priority order (highest priority first).
PRIORITY_PREFIXES = ("info@", "contact@", "hello@")

# File extensions that look like emails to the regex but are really filenames
# (e.g. "logo@2x.png", "sprite@3x.jpg"). Used to filter false positives.
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")

# Template / tracking placeholders that frequently appear in page source but are
# not real business contacts. Filtered out so they never win the priority pick.
PLACEHOLDER_LOCALPARTS = {
    "johndoe", "john.doe", "janedoe", "you", "your", "youremail", "your-email",
    "example", "name", "email", "test", "sample", "username", "user",
}
PLACEHOLDER_DOMAINS = {
    "example.com", "example.org", "domain.com", "yourdomain.com", "email.com",
    "sentry.io", "sentry.wixpress.com", "sentry-next.wixpress.com",
    "wixpress.com",
}


# --------------------------------------------------------------------------- #
# Scraping helpers
# --------------------------------------------------------------------------- #
def normalize_url(raw_url):
    """Return a fetchable URL, adding a scheme if the source omitted it."""
    url = str(raw_url).strip()
    if not url:
        return ""
    # Google Maps exports sometimes store the "Website" button as a relative
    # Google ad-click redirect (e.g. "/aclk?..."). These are not real business
    # sites and following them yields junk, so treat them as unusable.
    if url.startswith("/"):
        return ""
    if not urlparse(url).scheme:
        url = "http://" + url
    return url


def fetch(url):
    """GET a URL and return its text. Raises on any HTTP/network failure."""
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.text


def extract_emails(html):
    """Return a set of plausible email addresses found in the HTML text."""
    found = set()
    for match in EMAIL_REGEX.findall(html):
        candidate = match.strip(".").lower()
        # Drop obvious false positives such as "icon@2x.png".
        if candidate.endswith(IMAGE_EXTENSIONS):
            continue
        local, _, domain = candidate.partition("@")
        # Drop template/tracking placeholders (e.g. johndoe@, you@example.com).
        if local in PLACEHOLDER_LOCALPARTS or domain in PLACEHOLDER_DOMAINS:
            continue
        found.add(candidate)
    return found


def find_contact_url(html, base_url):
    """Return the first link that looks like a contact page, or None."""
    soup = BeautifulSoup(html, "html.parser")
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"]
        text = anchor.get_text(strip=True)
        if "contact" in href.lower() or "contact" in text.lower():
            return urljoin(base_url, href)
    return None


def choose_best_email(emails):
    """Pick the highest-priority email; fall back to any if none preferred."""
    if not emails:
        return None
    for prefix in PRIORITY_PREFIXES:
        for email in sorted(emails):
            if email.startswith(prefix):
                return email
    # No preferred mailbox found — return a deterministic "any" choice.
    return sorted(emails)[0]


def scrape_site(raw_url):
    """
    Scrape a single website and return the best email (or a sentinel string).

    Returns one of: SCRAPE_FAILED, NOT_FOUND, or an email address.
    (NO_WEBSITE is decided by the caller before a URL is ever passed in.)
    """
    url = normalize_url(raw_url)
    if not url:
        # Present in the sheet but not a usable URL (e.g. a Google ad redirect).
        return SCRAPE_FAILED

    # Fetch the homepage. If even this fails, the site is unreachable.
    try:
        homepage_html = fetch(url)
    except Exception:
        return SCRAPE_FAILED

    emails = extract_emails(homepage_html)

    # Look for a contact page and scrape it too (best effort — never fatal).
    try:
        contact_url = find_contact_url(homepage_html, url)
        if contact_url and contact_url != url:
            contact_html = fetch(contact_url)
            emails |= extract_emails(contact_html)
    except Exception:
        pass  # Contact page is optional; ignore its failures.

    best = choose_best_email(emails)
    return best if best else NOT_FOUND


def is_success(email_value):
    """True when the result string is a real email (a successful row)."""
    return email_value not in NON_EMAIL_RESULTS


def status_label(email_value):
    """Human-readable reason for the unsuccessful file's Status column."""
    return {
        NO_WEBSITE: "No website",
        SCRAPE_FAILED: "Website unreachable",
        NOT_FOUND: "No email found",
    }.get(email_value, "Email found")


# --------------------------------------------------------------------------- #
# Table helpers
# --------------------------------------------------------------------------- #
def find_column(df, wanted):
    """Return the real column name matching `wanted` case-insensitively."""
    for col in df.columns:
        if str(col).strip().lower() == wanted.lower():
            return col
    return None


def read_table(path):
    """Load a CSV or Excel file into a DataFrame based on its extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xls"):
        return pd.read_excel(path)
    return pd.read_csv(path)


def write_table(df, path):
    """Write a DataFrame to CSV or Excel based on the output extension."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xls"):
        df.to_excel(path, index=False)
    else:
        df.to_csv(path, index=False)


def resolve_website_value(value):
    """Return ('no website', None) for empty rows, else (None, url)."""
    if pd.isna(value) or str(value).strip() == "":
        return NO_WEBSITE, None
    return None, value


# --------------------------------------------------------------------------- #
# Batch scraping
# --------------------------------------------------------------------------- #
def scrape_dataframe(df, website_col, progress=None, max_workers=MAX_WORKERS):
    """
    Scrape every row of `df` concurrently and return a list of result strings
    aligned to df's row order.

    `progress(done, total, result)` is called after each row completes (optional);
    `result` is that row's result string, so callers can tally found/failed live.
    """
    total = len(df)
    websites = df[website_col].tolist()
    results = [None] * total
    done = 0

    def work(index, value):
        sentinel, url = resolve_website_value(value)
        if sentinel is not None:
            return index, sentinel
        try:
            return index, scrape_site(url)
        except Exception:
            return index, SCRAPE_FAILED

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(work, i, w) for i, w in enumerate(websites)]
        for future in as_completed(futures):
            index, result = future.result()
            results[index] = result
            done += 1
            if progress:
                progress(done, total, result)

    return results
