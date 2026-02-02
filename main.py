
import os
import re
import json
import time
import random
from datetime import datetime, date
from urllib.parse import urlparse

import requests
import pandas as pd


# -----------------------------
# Configuration / constants
# -----------------------------

CHART_CACHE_DIR = "cache/chart_cache"
os.makedirs(CHART_CACHE_DIR, exist_ok=True)

# Centralized HTTP headers used for all requests to Screener.in
HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    "Referer": "https://www.screener.in/"
}

# Config: when True, skip the randomized sleep after a cache HIT
SKIP_SLEEP_ON_CACHE_HIT = True

# Counters for cache diagnostics — updated during run
cache_hits = 0
cache_misses = 0


def get_chart_data_with_cache(company_id: int, days: int):
    """Retrieve chart JSON using a per-day cache.

    Cache filename: {company_id}_{days}_{YYYY-MM-DD}.json

    Returns:
        tuple: (data: dict, was_cached: bool)
    """
    today = date.today().strftime("%Y-%m-%d")
    cache_file = os.path.join(CHART_CACHE_DIR, f"{company_id}_{days}_{today}.json")

    # If cache exists for today, read and return it to avoid network calls
    if os.path.exists(cache_file):
        print(f"    [CACHE HIT] {company_id}_{days}_{today}")
        with open(cache_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data, True

    # Cache miss: call API, save JSON, return data
    print(f"    [CACHE MISS] Fetching from API: {company_id}_{days}_{today}")
    api_url = "https://www.screener.in/api/company/{}/chart/"
    params = {"q": "Index PE-Median Index PE", "days": days}

    response = requests.get(api_url.format(company_id), params=params, headers=HEADERS, timeout=30)
    response.raise_for_status()
    data = response.json()

    # Persist the response for future runs on the same day
    with open(cache_file, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)

    return data, False


def extract_company_code(url: str) -> str:
    """Return last path segment from a Screener company URL (the company code)."""
    path = urlparse(url).path.strip("/")
    return path.split("/")[-1]


def clean_company_name(name: str) -> str:
    """Clean extracted company/title string.

    Often the HTML title contains suffixes like "value and PE ratio | Constituents...".
    This function strips such suffixes and trims whitespace.
    """
    cleaned = re.split(r'\bvalue and PE ratio\b', name, flags=re.IGNORECASE)[0]
    cleaned = re.split(r'\s*\|\s*', cleaned)[0]
    return cleaned.strip()


def extract_company_id_and_name(url: str):
    """Scrape a Screener company page to extract `company_id` and `company_name`.

    The function attempts multiple patterns (JSON in page, HTML attributes, <title>)
    to be resilient to minor markup differences.
    """
    resp = requests.get(url, headers=HEADERS)
    resp.raise_for_status()
    html = resp.text

    company_id = None
    company_name = None

    # Pattern attempts for company_id (multiple fallbacks)
    m = re.search(r'"company_id"\s*:\s*(\d+)', html)
    if m:
        company_id = int(m.group(1))

    if company_id is None:
        m = re.search(r'"company"\s*:\s*{[^}]*"id"\s*:\s*(\d+)', html)
        if m:
            company_id = int(m.group(1))

    if company_id is None:
        m = re.search(r'data-row-company-id="(\d+)"', html)
        if m:
            company_id = int(m.group(1))

    # Company name: prefer embedded JSON 'company.name', fallback to <title>
    m = re.search(r'"company"\s*:\s*{[^}]*"name"\s*:\s*"([^"]+)"', html)
    if m:
        company_name = m.group(1)
    else:
        m = re.search(r'<title>(.*?)</title>', html, re.IGNORECASE | re.DOTALL)
        if m:
            company_name = m.group(1)

    if company_id is None or company_name is None:
        raise ValueError(f"Could not extract details for {url}")

    return clean_company_name(company_name), company_id


# ===============================
# Company URLs to process
# ===============================
# Each URL maps to a Nifty index on Screener.in
# We will scrape these to extract company_id and company_name

urls = [
    "https://www.screener.in/company/CNXAUTO/",
    "https://www.screener.in/company/NFINSERV25/",
    "https://www.screener.in/company/CNXFMCG/",
    "https://www.screener.in/company/CNXIT/",
    "https://www.screener.in/company/CNXMEDIA/",
    "https://www.screener.in/company/CNXMETAL/",
    "https://www.screener.in/company/CNXPHARMA/",
    "https://www.screener.in/company/CNXPSUBANK/",
    "https://www.screener.in/company/NIFPVTBANK/",
    "https://www.screener.in/company/CNXREALTY/",
    "https://www.screener.in/company/NFTHEALTHC/",
    "https://www.screener.in/company/NFTCONSDUR/",
    "https://www.screener.in/company/NIFTOILGAS/",
    "https://www.screener.in/company/NFTYMIDSMH/",
    "https://www.screener.in/company/NIFTY/",
    "https://www.screener.in/company/NIFTYJR/",
    "https://www.screener.in/company/BANKNIFTY/",
    "https://www.screener.in/company/CNXFINANCE/",
    "https://www.screener.in/company/NFTMIDSELE/"
]

# ===============================
# Period definitions
# ===============================
# Lookback periods for which we fetch historical PE data
# Keys: period label, Values: number of days to fetch

period_days = {
    "1Yr": 365,
    "3Yr": 1095,
    "5Yr": 1825,
    "Max": 9999
}


def fetch_and_parse_pe_data(company_id: int, company_code: str, company_name: str) -> list:
    """Fetch and parse PE metrics for a single company across all periods.

    For each period, this function:
    1. Calls get_chart_data_with_cache() to get (or fetch) the chart JSON
    2. Parses the datasets for 'Index PE' and 'Median Index PE'
    3. Calculates max/min PE values with dates
    4. Appends a row to the report

    Args:
        company_id: The Screener company ID
        company_code: The company code (e.g., 'NIFTY')
        company_name: The friendly company name (e.g., 'Nifty 50')

    Returns:
        list: A list of report row dicts, one per period (may be empty if errors occur)
    """
    rows = []

    for period, days in period_days.items():
        try:
            # Step 1: Get chart data from cache or API
            data, was_cached = get_chart_data_with_cache(company_id, days)

            # Step 2: Update cache statistics
            global cache_hits, cache_misses
            if was_cached:
                cache_hits += 1
            else:
                cache_misses += 1

            # Step 3: Sleep between requests (optional skip if cache was used)
            if not (SKIP_SLEEP_ON_CACHE_HIT and was_cached):
                time.sleep(random.uniform(2, 7))

            # Step 4: Parse datasets from JSON response
            index_pe_df = None
            median_pe = None
            current_pe = None

            for ds in data.get("datasets", []):
                # Extract "Index PE" time-series data
                if ds.get("label") == "Index PE":
                    values = ds.get("values", [])
                    if values:
                        index_pe_df = pd.DataFrame(values, columns=["date", "Index PE"])
                        index_pe_df["date"] = pd.to_datetime(index_pe_df["date"])
                        index_pe_df["Index PE"] = index_pe_df["Index PE"].astype(float)
                        # Current PE = the most recent (last) value in the series
                        current_pe = float(values[-1][1])

                # Extract "Median Index PE" (typically a single-row dataset)
                if "Median Index PE" in ds.get("label", ""):
                    values = ds.get("values", [])
                    if values:
                        median_pe = float(values[0][1])

            # Step 5: Calculate max/min if we have data
            if index_pe_df is not None and len(index_pe_df) > 0:
                max_row = index_pe_df.loc[index_pe_df["Index PE"].idxmax()]
                min_row = index_pe_df.loc[index_pe_df["Index PE"].idxmin()]

                # Step 6: Build report row
                row = {
                    "Company Code": company_code,
                    "Company Name": company_name,
                    "Company ID": company_id,
                    "Period": period,
                    "Days": days,
                    "Current PE": current_pe,
                    "Median Index PE": median_pe,
                    "Max Index PE": max_row["Index PE"],
                    "Max PE Date": max_row["date"].date(),
                    "Min Index PE": min_row["Index PE"],
                    "Min PE Date": min_row["date"].date()
                }
                rows.append(row)

        except Exception as e:
            print(f"  Error fetching data for period {period}: {e}")
            continue

    return rows


def main():
    """Main runner: iterate indices, fetch PE data, build and save report."""
    global cache_hits, cache_misses

    # Step 1: Initialize report rows
    all_rows = []

    # Step 2: Process each company URL
    for url in urls:
        try:
            # Extract company metadata from Screener page
            company_name, company_id = extract_company_id_and_name(url)
            company_code = extract_company_code(url)

            print(f"Processing {company_code} (ID: {company_id}) - {company_name}...")

            # Fetch PE data for all configured periods
            rows = fetch_and_parse_pe_data(company_id, company_code, company_name)
            all_rows.extend(rows)

        except Exception as e:
            print(f"Error processing {url}: {e}")
            continue

    # Step 3: Build DataFrame from all rows
    report_df = pd.DataFrame(all_rows)

    # Step 4: Display report
    print("\n" + "=" * 150)
    print(report_df.to_string())
    print("=" * 150)

    # Step 5: Save to Excel with timestamped filename
    timestamp = datetime.now().strftime("%d-%m-%Y_%H-%M")
    file_name = f"List_Indicies_MedianPE_Screener_{timestamp}.xlsx"
    report_df.to_excel(file_name, index=False)

    print(f"\nFile saved as: {file_name}")
    print(f"Total rows: {len(report_df)}")

    # Step 6: Print cache diagnostics
    try:
        total = cache_hits + cache_misses
        hit_pct = (cache_hits / total * 100) if total else 0
        print(f"\nCache summary: hits={cache_hits}, misses={cache_misses}, total_attempts={total}, hit_rate={hit_pct:.1f}%")
    except Exception:
        pass


if __name__ == "__main__":
    main()


