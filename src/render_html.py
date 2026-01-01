#!/usr/bin/env python3
"""
Flask renderer (moved to src/). Defaults to reading summary from ../data/summary.csv
and expiries from ../data/expiries.csv or ../data/expiries.xlsx when present.
"""
from __future__ import annotations

import argparse
import csv
import os
import time
from datetime import datetime
from typing import List, Dict, Optional

from flask import Flask, jsonify, render_template_string, request
import requests
import subprocess
import sys
import logging

APP = Flask(__name__)

# Configure basic logging so we can see URLs when handlers call external APIs
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

# default summary points to ../data/summary.csv (sibling "data" dir)
DEFAULT_SUMMARY = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data', 'summary.csv'))
DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data'))


def read_latest_rows(path: str, max_rows: int = 100) -> List[Dict[str, str]]:
  if not os.path.exists(path):
    return []

  with open(path, newline="", encoding="utf-8") as f:
    rdr = list(csv.reader(f))
  if not rdr:
    return []

  raw_header = rdr[0]
  data_rows = rdr[1:]

  if any(h.strip().lower() == 'expiry' for h in raw_header):
    fieldnames = raw_header
    dict_rows = []
    for row in data_rows:
      if len(row) < len(fieldnames):
        row = row + [''] * (len(fieldnames) - len(row))
      elif len(row) > len(fieldnames):
        row = row[: len(fieldnames)]
      dict_rows.append({fieldnames[i].strip(): row[i] for i in range(len(fieldnames))})
    return dict_rows[-max_rows:]

  augmented_header = raw_header[:3] + ['expiry'] + raw_header[3:]

  dict_rows: List[Dict[str, str]] = []
  for row in data_rows:
    if len(row) == len(raw_header) + 1:
      norm = row[:]
    elif len(row) == len(raw_header):
      norm = row[:3] + [''] + row[3:]
    else:
      if len(row) < len(augmented_header):
        norm = row + [''] * (len(augmented_header) - len(row))
      else:
        norm = row[: len(augmented_header)]

    dict_rows.append({augmented_header[i].strip(): norm[i] for i in range(len(augmented_header))})

  return dict_rows[-max_rows:]


def get_csv_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except Exception:
        return 0.0


from flask import make_response

@APP.route("/meta")
def meta():
    m = get_csv_mtime(DEFAULT_SUMMARY)
    payload = {
        "last_modified": m,
        "last_modified_iso": datetime.fromtimestamp(m).isoformat() if m else None
    }
    # Debug log so you can see server-side mtime changes
    logging.info(f"/meta -> mtime={m} path={DEFAULT_SUMMARY}")
    resp = make_response(jsonify(payload))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    return resp


@APP.route("/latest")
def latest():
  expiry = request.args.get('expiry')
  rows = read_latest_rows(DEFAULT_SUMMARY, max_rows=200)
  expiries = set()
  filtered = []
  for r in rows:
    e = r.get('expiry') if r.get('expiry') is not None else ''
    if e:
      expiries.add(e)
    if expiry and expiry != '':
      if str(r.get('expiry')) == expiry:
        filtered.append(r)
    else:
      filtered.append(r)

  def sort_key(ex):
    from datetime import datetime
    try:
      return datetime.strptime(ex, "%d-%b-%Y")
    except Exception:
      return ex

  try:
    expiries_list = sorted(list(expiries), key=sort_key)
  except Exception:
    expiries_list = sorted(list(expiries))

  return jsonify({"rows": filtered, "count": len(filtered), "expiries": expiries_list})


@APP.route('/expiries')
def expiries():
  symbol = request.args.get('symbol', 'NIFTY')

  xlsx_path_local = os.path.join(DATA_DIR, 'expiries.xlsx')
  csv_path_local = os.path.join(DATA_DIR, 'expiries.csv')

  # 1) try XLSX in data/
  if os.path.exists(xlsx_path_local):
    try:
      try:
        import openpyxl
      except Exception:
        openpyxl = None
      if openpyxl:
        wb = openpyxl.load_workbook(xlsx_path_local, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if rows:
          header = [str(c).strip().lower() if c is not None else '' for c in rows[0]]
          if 'expiry' in header:
            idx = header.index('expiry')
            start = 1
          else:
            idx = 1 if len(header) > 1 else 0
            start = 1
          expiries = []
          for r in rows[start:]:
            v = None
            try:
              v = r[idx]
            except Exception:
              v = None
            if v:
              expiries.append(str(v))
          return jsonify({"expiries": expiries, "count": len(expiries), "source": "xlsx_data"})
    except Exception:
      pass

  # 2) try CSV in data/
  if os.path.exists(csv_path_local):
    try:
      expiries = []
      with open(csv_path_local, newline='', encoding='utf-8') as f:
        rdr = csv.reader(f)
        rows = list(rdr)
      if rows:
        header = [h.strip().lower() for h in rows[0]]
        if 'expiry' in header:
          idx = header.index('expiry')
          for r in rows[1:]:
            if len(r) > idx and r[idx]:
              expiries.append(r[idx])
        else:
          for r in rows[1:]:
            if len(r) > 1 and r[1]:
              expiries.append(r[1])
      return jsonify({"expiries": expiries, "count": len(expiries), "source": "csv_data"})
    except Exception:
      pass

  # 3) fallback to NSE API
  try:
    info_url = f"https://www.nseindia.com/api/option-chain-contract-info?symbol={symbol}"
    headers = {
      "User-Agent": "Mozilla/5.0",
      "Accept": "application/json, text/plain, */*",
      "Referer": "https://www.nseindia.com/",
    }
    logging.info(f"Fetching expiries from NSE API: {info_url}")
    r = requests.get(info_url, headers=headers, timeout=6)
    r.raise_for_status()
    j = r.json()
    expiry_list = j.get('expiryDates') or j.get('expiryDatesList') or []
    return jsonify({"expiries": expiry_list, "count": len(expiry_list), "source": "nse_api"})
  except Exception as e:
    return jsonify({"expiries": [], "count": 0, "error": str(e)})


@APP.route('/fetch')
def fetch_once():
  expiry = request.args.get('expiry')
  symbol = request.args.get('symbol', 'NIFTY')
  if not expiry:
    return jsonify({"started": False, "error": "missing expiry"}), 400
  try:
    fetch_script = os.path.join(os.path.dirname(__file__), 'fetch_nse_option_chain.py')
    base = f"https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol={symbol}"
    url = base + f"&expiry={expiry}"
    cmd = [sys.executable, fetch_script, '--once', '--url', url, '--outdir', os.path.join(DATA_DIR)]
    logging.info(f"Starting one-off fetch: url={url}")
    logging.info(f"Spawn command: {cmd}")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return jsonify({"started": True, "pid": proc.pid})
  except Exception as e:
    return jsonify({"started": False, "error": str(e)})


@APP.route("/")
def index():
    html = """
    <!doctype html>
    <html>
    <head>
      <meta charset="utf-8" />
      <title>NSE OI Summary</title>
      <style>
        body { font-family: Arial, Helvetica, sans-serif; margin: 20px; }
        table { border-collapse: collapse; width: 100%; }
        th, td { border: 1px solid #ddd; padding: 8px; vertical-align: top; }
        th { background: #f4f4f4; }
        .details { white-space: normal; word-break: break-word; max-width: 300px; }
        .details div { padding: 2px 0; }
        .greater { background: #e6f4ea; color: #1b5e20; }
        .less { background: #fdecea; color: #7f1d1d; }
        .neutral { background: #ffffff; }
      </style>
    </head>
    <body>
      <h2>NSE Option-chain Summary (latest)</h2>
  <div id="meta">Loading...</div>
    <label for="expiry-select">Filter by expiry:</label>
    <select id="expiry-select"></select>
      <button id="fetch-expiry">Fetch for selected expiry</button>
  <div id="table">Loading table...</div>

      <script>
        let last_m = 0;
        async function fetchMeta(){
          try{
            const r = await fetch('/meta');
            const j = await r.json();
            return j.last_modified || 0;
          }catch(e){ console.error(e); return 0; }
        }
        async function fetchAndRender(selectedExpiry){
          // helper to parse expiries of form '09-Dec-2025'
          const monthMap = {Jan:0,Feb:1,Mar:2,Apr:3,May:4,Jun:5,Jul:6,Aug:7,Sep:8,Oct:9,Nov:10,Dec:11};
          function parseExpiry(ex){
            try{
              const parts = String(ex).split('-');
              if(parts.length!==3) return new Date(ex);
              const d = parseInt(parts[0],10);
              const m = monthMap[parts[1]];
              const y = parseInt(parts[2],10);
              return new Date(y, m, d);
            }catch(e){ return new Date(ex); }
          }

          // If caller requests AUTO, determine the current-week expiry from available expiries
          if(selectedExpiry === '__AUTO__'){
            // fetch unfiltered list to learn expiries
            try{
              const r0 = await fetch('/latest');
              const j0 = await r0.json();
              const expiries0 = j0.expiries || [];
              const sel0 = document.getElementById('expiry-select');
              const existing0 = new Set(Array.from(sel0.options).map(o=>o.value).filter(Boolean));
              for(const e of expiries0){ if(e) existing0.add(e); }
              const merged0 = Array.from(existing0);
              merged0.sort((a,b)=> parseExpiry(a) - parseExpiry(b));
              if(merged0.length>0){
                const t = new Date();
                const today = new Date(t.getFullYear(), t.getMonth(), t.getDate());
                const defaultExpiry = merged0.find(e=> parseExpiry(e) >= today) || merged0[merged0.length-1];
                selectedExpiry = defaultExpiry || '';
              } else {
                selectedExpiry = '';
              }
            }catch(e){
              // fallback: no change
              selectedExpiry = '';
            }
          }

          const q = selectedExpiry ? ('?expiry='+encodeURIComponent(selectedExpiry)) : '';
          const r = await fetch('/latest'+q);
          const j = await r.json();
          const rows = j.rows || [];
          const expiries = j.expiries || [];
          const meta = await fetch('/meta').then(r=>r.json()).catch(()=>null);
          document.getElementById('meta').innerText = meta && meta.last_modified_iso ? ('Last update: '+meta.last_modified_iso) : 'No data yet';

          const sel = document.getElementById('expiry-select');
          const cur = sel.value;
          const existing = new Set(Array.from(sel.options).map(o=>o.value).filter(Boolean));
          for(const e of expiries){ if(e) existing.add(e); }
            const merged = Array.from(existing);
            merged.sort((a,b)=> parseExpiry(a) - parseExpiry(b));
            sel.innerHTML = merged.map(e=>`<option value="${e}">${e}</option>`).join('');
          if(cur) sel.value = cur;
          else {
            // if no explicit selection requested, pick the current-week expiry (first expiry >= today)
            if(merged.length>0){
              const t = new Date();
              const today = new Date(t.getFullYear(), t.getMonth(), t.getDate());
              const defaultExpiry = merged.find(e=> parseExpiry(e) >= today) || merged[merged.length-1];
              if(defaultExpiry){
                sel.value = defaultExpiry;
                // re-fetch & render for the default expiry
                await fetchAndRender(defaultExpiry);
                return;
              }
            }
          }
          if(rows.length===0){ document.getElementById('table').innerText = 'No rows'; return; }
          let html = '<table><thead>';
          const keys = Object.keys(rows[0]);
          const seen = new Set();
          const filteredKeys = [];
          for(const k of keys){ const lk = k.toLowerCase(); if(!seen.has(lk)){ seen.add(lk); filteredKeys.push(k); } }
          html += '<tr>' + filteredKeys.map(k=>'<th>'+k+'</th>').join('') + '</tr>';
          html += '</thead><tbody>';
          for(let i=rows.length-1;i>=0;i--){
            const r = rows[i];
            const ceKeys = ['total_ce_change','totalCEchange','totalCE_change','total_CE_change'];
            const peKeys = ['total_pe_change','total_Pe_change','totalPE_change','total_PE_change'];
            let ceVal = 0, peVal = 0;
            for(const k of ceKeys){ if(r[k]!==undefined && r[k]!==null && r[k]!==''){ ceVal = parseFloat(String(r[k]).replace(/,/g,''))||0; break; } }
            for(const k of peKeys){ if(r[k]!==undefined && r[k]!==null && r[k]!==''){ peVal = parseFloat(String(r[k]).replace(/,/g,''))||0; break; } }

            html += '<tr>';
            for(const k of filteredKeys){
              let cell = '';
              const raw = r[k];
              if(raw===undefined || raw===null) cell = '';
              else if(k.toLowerCase().includes('ce_details') || k.toLowerCase().includes('pe_details')){
                const parts = String(raw).split(/;\s*/).filter(Boolean);
                cell = '<div class="details">' + parts.map(p=>`<div>${p}</div>`).join('') + '</div>';
              } else {
                cell = String(raw);
              }

              let cls = '';
              if(k.toLowerCase().includes('total_ce')){
                if(ceVal>peVal) cls = 'greater';
                else if(ceVal<peVal) cls = 'less';
                else cls = 'neutral';
              }
              if(k.toLowerCase().includes('total_pe')){
                if(peVal>ceVal) cls = 'greater';
                else if(peVal<ceVal) cls = 'less';
                else cls = 'neutral';
              }

              html += `<td class="${cls}">` + cell + `</td>`;
            }
            html += '</tr>';
          }
          html += '</tbody></table>';
          document.getElementById('table').innerHTML = html;
        }

        async function poll(){
          try{
            const m = await fetchMeta();
            if(m !== last_m){
              last_m = m;
              const selected = document.getElementById('expiry-select').value || '';
              await fetchAndRender(selected);
            }
          }catch(e){ console.error(e); }
          setTimeout(poll, 5000);
        }

        document.getElementById('expiry-select').addEventListener('change', async function(){
          const val = this.value || '';
          await fetchAndRender(val);
        });

        document.getElementById('fetch-expiry').addEventListener('click', async function(){
          const sel = document.getElementById('expiry-select');
          const val = sel.value || '';
          if(!val){ alert('Please select an expiry first'); return; }
          const btn = this;
          btn.disabled = true; btn.innerText = 'Fetching...';
          try{
            const res = await fetch('/fetch?expiry='+encodeURIComponent(val));
            const j = await res.json();
            if(j.started){
              let last = await fetchMeta();
              const deadline = Date.now() + 15000;
              while(Date.now() < deadline){
                await new Promise(r=>setTimeout(r,1000));
                const m = await fetchMeta();
                if(m !== last){ break; }
              }
              await fetchAndRender(val);
            } else {
              alert('Failed to start fetch: '+(j.error||JSON.stringify(j)));
            }
          }catch(e){ alert('Error starting fetch: '+e); }
          btn.disabled = false; btn.innerText = 'Fetch for selected expiry';
        });

        (async ()=>{
          try{
            const r = await fetch('/expiries');
            const j = await r.json();
            const remote = j.expiries || [];
            const sel = document.getElementById('expiry-select');
            const existing = new Set(Array.from(sel.options).map(o=>o.value).filter(Boolean));
            for(const e of remote){ if(!existing.has(e)){ sel.innerHTML += `<option value="${e}">${e}</option>`; } }
          }catch(e){ /* ignore */ }
          await fetchAndRender('');
          last_m = await fetchMeta(); // seed last_m with current mtime after the initial render
          setTimeout(poll, 5000);
        })();
      </script>
    </body>
    </html>
    """
    return render_template_string(html)


def main():
    global DEFAULT_SUMMARY
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--summary", default=DEFAULT_SUMMARY, help="Path to summary.csv")
    args = p.parse_args()
    DEFAULT_SUMMARY = args.summary
    print(f"Serving HTML on http://{args.host}:{args.port} reading {DEFAULT_SUMMARY}")
    APP.run(host=args.host, port=args.port, debug=False)


if __name__ == '__main__':
    main()
