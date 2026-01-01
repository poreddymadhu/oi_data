#!/usr/bin/env python3
"""
Fetch NSE option-chain JSON periodically and compute sums.

Code lives in src/, data defaults to ../data/ so data and code are separated.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import requests
import subprocess
import webbrowser

from sendNotification import send_telegram_message


DEFAULT_SYMBOL = "NIFTY"
BASE_OPTION_CHAIN_URL = "https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol={symbol}"
CONTRACT_INFO_URL = "https://www.nseindia.com/api/option-chain-contract-info?symbol={symbol}"

# Data directory is a sibling of src/
DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data'))


def round_spot(value: float, step: int) -> int:
    return int(round(value / step) * step)


def fetch_json(url: str, timeout: int = 15) -> Optional[Dict]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/115.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.nseindia.com/",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"[ERROR] fetching URL failed: {e}")
        return None


def save_raw_json(data: Dict, outdir: str) -> str:
    os.makedirs(outdir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.join(outdir, f"option_chain_{ts}.json")
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return filename


def build_maps(records: List[Dict]) -> Tuple[Dict[int, Dict], Dict[int, Dict]]:
    ce_map: Dict[int, Dict] = {}
    pe_map: Dict[int, Dict] = {}
    for row in records:
        ce = row.get("CE")
        pe = row.get("PE")
        sp = row.get("strikePrice")
        if sp is None:
            try:
                if ce:
                    sp = int(ce.get("strikePrice"))
                elif pe:
                    sp = int(pe.get("strikePrice"))
            except Exception:
                sp = None
        try:
            sp_int = int(sp) if sp is not None else None
        except Exception:
            sp_int = None

        if ce and isinstance(ce, dict) and sp_int is not None:
            ce_map[sp_int] = ce
        if pe and isinstance(pe, dict) and sp_int is not None:
            pe_map[sp_int] = pe

    return ce_map, pe_map


def compute_sum_change(map_: Dict[int, Dict], strikes: List[int]) -> Tuple[int, List[str]]:
    details: List[str] = []
    total = 0
    for s in strikes:
        entry = map_.get(s)
        if entry is None:
            details.append(f"{s}:MISSING")
            continue
        cio = entry.get("changeinOpenInterest")
        try:
            val = int(cio)
        except Exception:
            try:
                val = int(float(cio))
            except Exception:
                val = 0
        total += val
        details.append(f"{s}:{val}")
    return total, details


def append_summary(
    outdir: str,
    timestamp: str,
    underlying: float,
    rounded_spot: int,
    expiry: Optional[str],
    total_ce: int,
    details_ce: List[str],
    total_pe: int,
    details_pe: List[str],
    signal: str,
):
    os.makedirs(outdir, exist_ok=True)
    csvfile = os.path.join(outdir, "summary.csv")
    header = "timestamp,underlyingValue,rounded_spot,expiry,total_ce_change,ce_details,total_pe_change,total_Pe_change,pe_details,signal\n"
    if not os.path.exists(csvfile):
        with open(csvfile, "w", encoding="utf-8") as f:
            f.write(header)
    expiry_safe = expiry or ""
    row = (
        f"{timestamp},{underlying},{rounded_spot},{expiry_safe},{total_ce},\"{';'.join(details_ce)}\",{total_pe},{total_pe},\"{';'.join(details_pe)}\",{signal}\n"
    )

    max_attempts = 6
    for attempt in range(1, max_attempts + 1):
        try:
            with open(csvfile, "a", encoding="utf-8") as f:
                f.write(row)
            break
        except PermissionError as e:
            if attempt == max_attempts:
                raise
            wait = 0.5 * attempt
            print(f"[WARN] Permission denied writing {csvfile}, retrying in {wait:.1f}s (attempt {attempt}/{max_attempts})")
            time.sleep(wait)


def process_once(url: str, outdir: str, step: int) -> None:
    data = fetch_json(url)
    if data is None:
        print("[WARN] No data returned, skipping this run.")
        return

    records = data.get("records") or {}
    timestamp = records.get("timestamp") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    underlying = records.get("underlyingValue")
    raw_data = records.get("data") or []

    if underlying is None:
        print("[WARN] 'underlyingValue' missing in response; skipping computation.")
        save_raw_json(data, outdir)
        return

    raw_file = save_raw_json(data, outdir)
    print(f"[INFO] Saved raw JSON to {raw_file}")

    rounded = round_spot(float(underlying), step)
    ce_map, pe_map = build_maps(raw_data)

    strikes_ce = [rounded + i * step for i in range(1, 6)]
    total_ce, details_ce = compute_sum_change(ce_map, strikes_ce)

    strikes_pe = [rounded - i * step for i in range(1, 6)]
    total_pe, details_pe = compute_sum_change(pe_map, strikes_pe)

    signal = "WAIT"
    ce_val = float(total_ce) if total_ce is not None else 0.0
    pe_val = float(total_pe) if total_pe is not None else 0.0
    if pe_val >= 50000 and (ce_val == 0 or (pe_val / ce_val) >= 2.5):
        signal = "SELL CALLS"
    elif ce_val >= 50000 and (pe_val == 0 or (ce_val / pe_val) >= 2.5):
        signal = "SELL PUTS"

    # Added ratio calculation for signal
    if signal == "SELL CALLS":
        ratio = ce_val != 0 and pe_val / ce_val or float('inf')
        ratio = f"PE Dominant-> {ratio:.2f}"
    elif signal == "SELL PUTS":
        ratio = pe_val != 0 and ce_val / pe_val or float('inf')
        ratio = f"CE Dominant-> {ratio:.2f}"
    else:
        ratio = None    

    telegram_message = (
    f"\nTimestamp: {timestamp}\n"
    f"Underlying: {underlying}\n"
    f"SumCEchange: {total_ce}\n"
    f"SumPEchange: {total_pe}\n\n"
    f"Ratio: {ratio}\n\n"
    f"signal: {signal}"
    )
    

    # Send to Telegram
    send_telegram_message(telegram_message)
    
    print(
        f"[INFO] {timestamp} underlying={underlying} rounded={rounded} sumCEchange={total_ce} details={details_ce} sumPEchange={total_pe} details={details_pe} signal={signal}"
    )

    expiry_str = None
    try:
        records_expiry = records.get("expiryDate")
        if records_expiry:
            expiry_str = records_expiry
    except Exception:
        expiry_str = None

    if not expiry_str and "expiry=" in url:
        try:
            q = url.split("expiry=", 1)[1]
            expiry_str = q.split("&", 1)[0]
        except Exception:
            expiry_str = None

    append_summary(outdir, timestamp, underlying, rounded, expiry_str, total_ce, details_ce, total_pe, details_pe, signal+(f" ({ratio})" if ratio else ""))


def main():
    p = argparse.ArgumentParser(description="Fetch NSE option-chain and compute CE OI changes")
    p.add_argument("--url", default=None, help="API URL to fetch. If omitted and --auto-expiry is enabled the script will choose expiry automatically.")
    p.add_argument("--symbol", default=DEFAULT_SYMBOL, help="Underlying symbol (default NIFTY)")
    p.add_argument("--no-auto-expiry", dest="auto_expiry", action="store_false", help="Disable auto expiry selection from contract-info API")
    p.set_defaults(auto_expiry=True)
    p.add_argument("--interval", type=int, default=180, help="Interval in seconds between fetches (default 180)")
    p.add_argument("--step", type=int, default=50, help="Strike grid step for rounding (default 50)")
    p.add_argument("--outdir", default=DATA_DIR, help="Output directory (default ../data)")
    p.add_argument("--once", action="store_true", help="Run once and exit (useful for testing)")
    p.add_argument("--serve", action="store_true", help="Start the HTML renderer (render_html.py) if it's not running")
    p.add_argument("--serve-host", default="127.0.0.1", help="Host for the HTML renderer")
    p.add_argument("--serve-port", type=int, default=8000, help="Port for the HTML renderer")
    p.add_argument("--open-browser", action="store_true", help="Open the default browser to the renderer URL after starting it")
    args = p.parse_args()

    outdir = args.outdir
    os.makedirs(outdir, exist_ok=True)

    renderer_proc = None
    def ensure_renderer(host: str, port: int, summary_path: str):
        url = f"http://{host}:{port}/meta"
        try:
            r = requests.get(url, timeout=2)
            if r.ok:
                print(f"[INFO] Renderer already running at {url}")
                return None
        except Exception:
            pass
        # Try to start the renderer in-process (so Ctrl+C in this terminal stops both)
        try:
            import threading
            # import the renderer module (it's a sibling module in src/)
            import importlib
            render_mod = importlib.import_module("render_html")
            # set the summary path the renderer should use
            try:
                render_mod.DEFAULT_SUMMARY = summary_path
            except Exception:
                pass

            def run_app():
                # disable the Werkzeug reloader which spawns a child process
                render_mod.APP.run(host=host, port=port, debug=False, use_reloader=False)

            print(f"[INFO] Starting renderer in-thread on http://{host}:{port}")
            t = threading.Thread(target=run_app, daemon=True)
            t.start()
            # wait briefly for /meta to respond
            url = f"http://{host}:{port}/meta"
            deadline = time.time() + 8.0
            while time.time() < deadline:
                try:
                    r = requests.get(url, timeout=1)
                    if r.ok:
                        return t
                except Exception:
                    time.sleep(0.2)
            print(f"[WARN] renderer thread started but did not respond at {url} after startup timeout")
            return t
        except Exception:
            # fallback: spawn as a subprocess (older behavior)
            render_script = os.path.join(os.path.dirname(__file__), "render_html.py")
            if not os.path.exists(render_script):
                print(f"[WARN] renderer script not found at {render_script}; cannot start renderer.")
                return None
            cmd = [sys.executable, render_script, "--host", host, "--port", str(port), "--summary", summary_path]
            print(f"[INFO] Starting renderer as subprocess with: {' '.join(cmd)}")
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            url = f"http://{host}:{port}/meta"
            deadline = time.time() + 8.0
            while time.time() < deadline:
                try:
                    r = requests.get(url, timeout=1)
                    if r.ok:
                        return proc
                except Exception:
                    time.sleep(0.3)
            print(f"[WARN] renderer did not respond at {url} after startup timeout")
            return proc

    def resolve_url_for_symbol(symbol: str) -> str:
        if args.url:
            return args.url
        base = BASE_OPTION_CHAIN_URL.format(symbol=symbol)
        if not args.auto_expiry:
            return base
        try:
            info_url = CONTRACT_INFO_URL.format(symbol=symbol)
            r = requests.get(info_url, timeout=6, headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json, text/plain, */*",
                "Referer": "https://www.nseindia.com/",
            })
            r.raise_for_status()
            j = r.json()
            expiry_list = j.get("expiryDates") or j.get("expiryDatesList") or []
            today = datetime.now().date()
            parsed = []
            for ex in expiry_list:
                try:
                    dt = datetime.strptime(ex, "%d-%b-%Y").date()
                    parsed.append((dt, ex))
                except Exception:
                    continue
            parsed.sort()
            chosen = None
            for dt, ex in parsed:
                if dt >= today:
                    chosen = ex
                    break
            if not chosen and parsed:
                chosen = parsed[-1][1]
            if chosen:
                return base + f"&expiry={chosen}"
        except Exception as e:
            print(f"[WARN] failed to resolve expiry from contract-info: {e}")
        return base

    if args.once:
        url_to_use = resolve_url_for_symbol(args.symbol)
        print(f"[INFO] Using URL: {url_to_use}")
        process_once(url_to_use, outdir, args.step)
        return

    if args.serve:
        summary_path = os.path.join(outdir, "summary.csv")
        try:
            renderer_proc = ensure_renderer(args.serve_host, args.serve_port, summary_path)
            if args.open_browser:
                url = f"http://{args.serve_host}:{args.serve_port}"
                try:
                    opened = webbrowser.open(url, new=2)
                    if not opened:
                        print(f"[WARN] webbrowser.open returned False; please open {url} manually")
                except Exception as e:
                    print(f"[WARN] failed to open browser automatically: {e}. Please open {url} manually")
        except Exception as e:
            print(f"[WARN] failed to start renderer: {e}")

    print(f"[INFO] Starting fetch loop: interval={args.interval}s step={args.step} outdir={outdir}")
    try:
        while True:
            start = time.time()
            url_to_use = resolve_url_for_symbol(args.symbol)
            print(f"[INFO] Using URL: {url_to_use}")
            process_once(url_to_use, outdir, args.step)
            elapsed = time.time() - start
            wait = max(0, args.interval - elapsed)
            print(f"[INFO] Sleeping {wait:.1f}s until next fetch")
            time.sleep(wait)
    except KeyboardInterrupt:
        print("[INFO] Interrupted by user, exiting...")
    finally:
        if renderer_proc:
            try:
                renderer_proc.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    main()
