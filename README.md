# NSE Option Chain fetcher

This project separates code and data by placing Python source files in `src/` and runtime data in `data/`.

Layout
- `src/` - all Python source (fetcher, renderer, helpers).
- `data/` - output files (CSV, raw JSON, exported expiries). Example files already present: `data/summary.csv`, `data/expiries.csv`.
- top-level scripts (e.g. `fetch_nse_option_chain.py`, `render_html.py`, `export_expiries.py`) are thin launchers that run the code in `src/`.

Defaults and assumptions
- Default interval: 180 seconds (3 minutes).
- Default strike grid rounding step: 50 (so 25960 -> 25950 or 26000). Change with `--step`.
- The UI and fetcher use `data/summary.csv` and `data/expiries.csv` by default.

Files created by the fetcher
- `data/option_chain_YYYYMMDD_HHMMSS.json` — raw JSON responses (one per fetch).
- `data/summary.csv` — appended CSV rows with columns including: timestamp, underlyingValue, rounded_spot, expiry, total_ce_change, ce_details, total_pe_change, total_Pe_change, pe_details, signal.
0:
python c:\oi_data\src\my_run.py (This will start and wait for 9.15am to start actual)

Quick start (Windows PowerShell)
1. Install dependencies:

```powershell
python -m pip install -r c:\oi_data\requirements.txt
```

2. Run once (for testing):

```powershell
python c:\oi_data\fetch_nse_option_chain.py --once
```

3. Run continuously (example: every 3 minutes):

```powershell
python c:\oi_data\fetch_nse_option_chain.py --interval 180 --serve --open-browser
```

working: 
python C:\oi_data\src\fetch_nse_option_chain.py --interval 180 --serve --serve-host 127.0.0.1 --serve-port 8000 --open-browser


Notes
- The renderer reads `data/summary.csv` and serves a small web UI. If you want to force expiries to come from a local file, drop an `expiries.csv` or `expiries.xlsx` into `data/`.
- If you prefer not to use the wrappers, run the src scripts directly, e.g.:

```powershell
python c:\oi_data\src\fetch_nse_option_chain.py --once --outdir c:\oi_data\data
python c:\oi_data\src\render_html.py --host 127.0.0.1 --port 8000 --summary c:\oi_data\data\summary.csv
```

Signal logic and PE/CE computation
- The fetcher computes 5-strike CE and PE sums (excluding the spot) and writes a `signal` column with values `SELL CALLS`, `SELL PUTS`, or `WAIT`.

If you'd like I can also:
- Move the remaining `expiries.xlsx` into `data/` (it's currently left in the repo root because it's a binary). I can attempt to copy it into `data/` as well if you want.
- Add a small command that migrates any existing data files into `data/` automatically.
