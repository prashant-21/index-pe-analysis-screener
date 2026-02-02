# Screener PE Metrics

Small utilities to fetch P/E metrics (Index PE, Median PE, Max/Min PE) from Screener.in for multiple Nifty indices and save consolidated reports.

## Repository layout

```
project_root/
├── main.py                # Cache-aware runner that builds consolidated report
├── cache/
│   ├── company_meta.csv   # List of indices (code, name, id, url)
│   └── chart_cache/       # Per-company/day cached API JSON files
└── output/
    └── reports/           # Saved Excel reports
```

Other scripts in parent folder (examples): `AI1.py`, `AI2.py`, `AI3.py` — earlier prototypes.

## Requirements

- Python 3.8+
- Packages:
  - requests
  - pandas

Install with:

```bash
python -m pip install requests pandas
```

(Alternatively create a virtualenv before installing.)

## How it works

- `main.py` iterates the indices listed in `cache/company_meta.csv` and for each configured `period_days` it requests the Screener chart API for `Index PE` and `Median Index PE`.
- API responses are cached per company × period × day under `cache/chart_cache/` with filenames like `1272649_365_2026-02-03.json`.
- On subsequent runs the cached JSON is used (cache hit) and the script skips the network call.
- When data is parsed, a consolidated DataFrame is written to an Excel file in the working directory. Filenames follow `List_Indicies_MedianPE_Screener_{timestamp}.xlsx`.

## Cache behavior

- Cache directory: `cache/chart_cache`
- Cache filename format: `{company_id}_{days}_{YYYY-MM-DD}.json`
- Cache decision (per company_id, days):
  - If file exists for today's date → read JSON from cache and skip API call.
  - Else → call API, save JSON to cache, and use the response.

## Config / Tuning

Open `main.py` and adjust:

- `period_days` — which lookback periods to fetch. Example default in repo (4 periods):

```python
period_days = {
    "1Yr": 365,
    "3Yr": 1095,
    "5Yr": 1825,
    "Max": 9999
}
```

- `SKIP_SLEEP_ON_CACHE_HIT` (default: `True`) — when `True`, the script will skip the randomized sleep after a cache HIT. Set to `False` to always sleep between calls.

- Randomized sleep range is `random.uniform(2, 7)` seconds (helps avoid rate limits when hitting the network).

## Running

From `project_root` run:

```powershell
python main.py
```

Example output in console shows progress, cache hits/misses and final summary:

- `File saved as: List_Indicies_MedianPE_Screener_03-02-2026_01-52.xlsx`
- `Total rows: 72`
- `Cache summary: hits=76, misses=0, total_attempts=76, hit_rate=100.0%`

## Troubleshooting

- If you see HTTP 429 (Too Many Requests) during a fresh run, increase the sleep interval or reduce parallel fetches (or run during off-peak hours).
- If a company produces no report rows, inspect its cached JSON under `cache/chart_cache/` to verify the `datasets` content.

## Extending

- Add more indices to `cache/company_meta.csv` (format: `Company Code,Company Name,Company ID,URL`).
- Change `period_days` to include other lookbacks (e.g., `1M`, `6M`, `10Yr`).
- Add flags or CLI arguments to `main.py` to control cache behavior, output folder, or which indices to run.

## License

No license included. Add one if you plan to publish this repository.
