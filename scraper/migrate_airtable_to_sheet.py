"""One-off (safe to re-run): copy every Airtable job into the Google Sheet.

Descriptions go to descriptions.sqlite (see jobs_store.py). Airtable itself is only read, never changed,
so it stays as a backup. Jobs already in the sheet (same ID) are skipped, so a second run only adds what's new.
"""
import os

import requests
from dotenv import load_dotenv

import jobs_store as J

load_dotenv(J.ROOT / ".env")
TOKEN, BASE = os.getenv("AIRTABLE_TOKEN"), os.getenv("AIRTABLE_BASE_ID")


def export():
    recs, offset = [], None
    while True:
        params = {"pageSize": 100}
        if offset:
            params["offset"] = offset
        r = requests.get(f"https://api.airtable.com/v0/{BASE}/Jobs", headers={"Authorization": f"Bearer {TOKEN}"},
                         params=params, timeout=60)
        r.raise_for_status()
        d = r.json()
        recs += d.get("records", [])
        offset = d.get("offset")
        if not offset:
            return recs


def main():
    store = J.JobStore()
    have = {r["ID"] for r in store.rows()}
    recs = export()
    todo = [r for r in recs if r["id"] not in have]
    todo.sort(key=lambda r: r["fields"].get("Date Found") or "")
    print(f"Airtable has {len(recs)} jobs; {len(have)} already in the sheet; copying {len(todo)}")
    for n in range(0, len(todo), 1000):
        store.append(todo[n:n + 1000])
        print(f"  copied {min(n + 1000, len(todo))}/{len(todo)}")
    rows = store.rows()
    print(f"Sheet now has {len(rows)} jobs; descriptions stored: {len(J.get_descriptions())}")


if __name__ == "__main__":
    main()
