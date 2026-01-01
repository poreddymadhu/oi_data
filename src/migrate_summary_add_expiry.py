#!/usr/bin/env python3
"""One-time migration: add 'expiry' column to existing summary.csv in data/ where missing.
"""
import csv
import os
from shutil import move

PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'summary.csv')
PATH = os.path.abspath(PATH)
if not os.path.exists(PATH):
    print('summary.csv not found; nothing to do.')
    raise SystemExit(0)

with open(PATH, newline='', encoding='utf-8') as f:
    rows = list(csv.reader(f))
if not rows:
    print('summary.csv empty; nothing to do.')
    raise SystemExit(0)

header = rows[0]
data = rows[1:]
if any(h.strip().lower() == 'expiry' for h in header):
    print('summary.csv already contains expiry column; nothing to do.')
    raise SystemExit(0)

augmented_header = header[:3] + ['expiry'] + header[3:]
out_path = PATH + '.migrated'
with open(out_path, 'w', newline='', encoding='utf-8') as f:
    w = csv.writer(f)
    w.writerow(augmented_header)
    for row in data:
        if len(row) == len(header) + 1:
            norm = row[:]
        elif len(row) == len(header):
            norm = row[:3] + [''] + row[3:]
        else:
            if len(row) < len(augmented_header):
                norm = row + [''] * (len(augmented_header) - len(row))
            else:
                norm = row[: len(augmented_header)]
        w.writerow(norm)

backup = PATH + '.backup'
move(PATH, backup)
move(out_path, PATH)
print(f'Migration complete. Original backed up to {backup}')
