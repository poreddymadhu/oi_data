#!/usr/bin/env python3
"""Fetch expiry dates and write to data/expiries.csv and data/expiries.xlsx
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime

import requests

CONTRACT_INFO_URL = "https://www.nseindia.com/api/option-chain-contract-info?symbol={symbol}"
DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data'))
OUT_CSV = os.path.join(DATA_DIR, "expiries.csv")
OUT_XLSX = os.path.join(DATA_DIR, "expiries.xlsx")


def fetch_expiries(symbol: str):
    url = CONTRACT_INFO_URL.format(symbol=symbol)
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.nseindia.com/",
    }
    r = requests.get(url, headers=headers, timeout=10)
    r.raise_for_status()
    j = r.json()
    expiry_list = j.get("expiryDates") or j.get("expiryDatesList") or []
    return expiry_list


def write_csv(symbol: str, expiries: list[str]):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "expiry"])
        for e in expiries:
            w.writerow([symbol, e])
    print(f"Wrote {len(expiries)} expiries to {OUT_CSV}")


def write_xlsx(symbol: str, expiries: list[str]):
    try:
        from openpyxl import Workbook
    except Exception:
        print("openpyxl not available; skipping XLSX output (install openpyxl to enable)")
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "expiries"
    ws.append(["symbol", "expiry"])  # header
    for e in expiries:
        ws.append([symbol, e])
    wb.save(OUT_XLSX)
    print(f"Wrote {len(expiries)} expiries to {OUT_XLSX}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--symbol", default="NIFTY")
    args = p.parse_args()

    symbol = args.symbol
    try:
        expiries = fetch_expiries(symbol)
    except Exception as e:
        print(f"Failed to fetch expiries: {e}")
        sys.exit(2)

    write_csv(symbol, expiries)
    write_xlsx(symbol, expiries)


if __name__ == '__main__':
    main()
