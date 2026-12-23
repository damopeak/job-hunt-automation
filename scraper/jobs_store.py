"""Job storage on Google Sheets (replaced Airtable on 18 Oct 2026).

- Spreadsheet JOBS_SHEET_ID (tab "Jobs"): one row per job, same fields Airtable had.
  The job dashboard site and the Command Centre read it through the dashboard's Netlify functions.
- Descriptions (up to 20,000 characters each, 40M+ in total) are too big for a fast Sheet, so they live
  in descriptions.sqlite next to this file. Only the rating scripts on this PC use them.

Access is the dashboard's Google service account (google_service_account.json, git-ignored),
which has Editor access to the spreadsheet.

Scripts use Airtable-shaped records ({"id": ..., "fields": {...}}) so the rating code didn't have to change.
"""
import logging
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent / ".env")
except ImportError:
    pass

ROOT = Path(__file__).parent
SHEET_ID = os.getenv("JOBS_SHEET_ID", "")   # the jobs spreadsheet (set in .env)
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
TAB = "Jobs"
KEY_FILE = ROOT / "google_service_account.json"
DESC_DB = ROOT / "descriptions.sqlite"
API = "https://sheets.googleapis.com/v4/spreadsheets"
COLUMNS = ["ID", "Job Title", "Company", "Rating", "Status", "Source", "Location", "Salary", "URL", "Date Found",
           "Date Posted", "Keywords", "Seniority Match", "Rating Notes", "Flag Category", "Flag Note",
           "CV PDF Link", "Cover Letter PDF Link", "Materials Generated", "Last Modified"]
MAX_CELL = 49000     # Google Sheets caps a cell at 50,000 characters


def _letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


LAST_COL = _letter(len(COLUMNS) - 1)


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else ""
    if isinstance(v, (int, float)):
        return v
    v = str(v)
    return v[:MAX_CELL]


# ---------- descriptions (local SQLite) ----------
_db_lock = threading.Lock()


def _db():
    con = sqlite3.connect(DESC_DB, timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS descriptions (id TEXT PRIMARY KEY, text TEXT)")
    return con


def set_descriptions(pairs):
    """pairs: iterable of (job id, description)."""
    with _db_lock, _db() as con:
        con.executemany("INSERT OR REPLACE INTO descriptions (id, text) VALUES (?, ?)", [(i, t or "") for i, t in pairs])


def get_descriptions(ids=None):
    with _db_lock, _db() as con:
        if ids is None:
            return dict(con.execute("SELECT id, text FROM descriptions"))
        out = {}
        ids = list(ids)
        for n in range(0, len(ids), 500):
            part = ids[n:n + 500]
            out.update(con.execute(f"SELECT id, text FROM descriptions WHERE id IN ({','.join('?' * len(part))})", part))
        return out


# ---------- the sheet ----------
class JobStore:
    def __init__(self):
        self._creds = service_account.Credentials.from_service_account_file(
            str(KEY_FILE), scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self._lock = threading.Lock()
        self._rows = None

    def _headers(self):
        if not self._creds.valid:
            self._creds.refresh(Request())
        return {"Authorization": f"Bearer {self._creds.token}"}

    def _call(self, method, url, **kw):
        for attempt in range(7):
            try:
                r = requests.request(method, url, headers=self._headers(), timeout=120, **kw)
            except requests.RequestException as e:
                if attempt == 6:
                    raise
                time.sleep(3 * (attempt + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:   # Sheets allows ~60 writes a minute
                time.sleep(min(60, 5 * (attempt + 1)))
                continue
            r.raise_for_status()
            return r.json() if r.content else {}
        r.raise_for_status()

    # --- reading ---
    def rows(self, refresh=True):
        """Every job row as a dict of column -> value, plus "_row" (the sheet row number)."""
        if self._rows is not None and not refresh:
            return self._rows
        data = self._call("GET", f"{API}/{SHEET_ID}/values/{TAB}!A2:{LAST_COL}",
                          params={"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "FORMATTED_STRING"})
        out = []
        for n, vals in enumerate(data.get("values", []), start=2):
            d = {c: (vals[i] if i < len(vals) else "") for i, c in enumerate(COLUMNS)}
            if d["ID"]:
                d["_row"] = n
                out.append(d)
        self._rows = out
        return out

    def records(self, status=None, with_description=False):
        """Airtable-shaped records: [{"id": ..., "fields": {...}}], blank fields left out."""
        rows = [r for r in self.rows() if status is None or r.get("Status") == status]
        desc = get_descriptions([r["ID"] for r in rows]) if with_description else {}
        out = []
        for r in rows:
            f = {c: r[c] for c in COLUMNS[1:] if r.get(c) not in ("", None)}
            if desc.get(r["ID"]):
                f["Description"] = desc[r["ID"]]
            out.append({"id": r["ID"], "fields": f})
        return out

    def get_all_urls(self) -> set:
        return {r["URL"] for r in self.rows() if r.get("URL")}

    def get_all_company_titles(self) -> set:
        return {(str(r["Company"]).lower().strip(), str(r["Job Title"]).strip())
                for r in self.rows(refresh=False) if r.get("Company") and r.get("Job Title")}

    # --- writing ---
    def append(self, records):
        """records: Airtable-shaped dicts ({"id", "fields"}). Descriptions go to the local file."""
        rows, descs = [], []
        for rec in records:
            f = rec["fields"]
            rows.append([_cell(rec["id"])] + [_cell(f.get(c)) for c in COLUMNS[1:]])
            if f.get("Description"):
                descs.append((rec["id"], f["Description"]))
        if descs:
            set_descriptions(descs)
        with self._lock:
            for n in range(0, len(rows), 500):
                self._call("POST", f"{API}/{SHEET_ID}/values/{TAB}!A1:{LAST_COL}:append",
                           params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                           json={"values": rows[n:n + 500]})
        self._rows = None

    def add_job(self, job, rating: dict) -> bool:
        """Same behaviour as the old AirtableClient.add_job (the scraper's live path)."""
        try:
            missing = [f for f, v in [("Salary", job.salary), ("Location", job.location), ("Company", job.company),
                                      ("Description", job.description)] if not v]
            notes = rating.get("notes", "")
            if missing:
                notes = (notes + f" Missing: {', '.join(missing)}.").strip()
            fields = {
                "Job Title": job.title, "URL": job.url, "Source": job.source, "Keywords": job.keywords,
                "Date Found": _now(), "Rating": rating.get("rating"),
                "Seniority Match": "Yes" if rating.get("seniority_match") else "No",
                "Rating Notes": notes, "Status": "Not applied", "Last Modified": _now(),
                "Date Posted": (job.date_posted or "")[:10], "Company": job.company, "Location": job.location,
                "Salary": job.salary, "Description": job.description,
                "Flag Category": rating.get("flag_category"), "Flag Note": rating.get("flag_note"),
            }
            self.append([{"id": "j" + uuid.uuid4().hex[:13], "fields": fields}])
            return True
        except Exception as e:
            logger.error(f"Google Sheet error for '{job.title}': {e} — {getattr(getattr(e, 'response', None), 'text', '')}")
            return False

    def update(self, updates):
        """updates: [{"id": ..., "fields": {...}}] like Airtable's PATCH. Blank or None clears a field."""
        by_id = {r["ID"]: r["_row"] for r in self.rows()}
        data, descs, missing = [], [], []
        for u in updates:
            row = by_id.get(u["id"])
            if not row:
                missing.append(u["id"])
                continue
            f = dict(u["fields"])
            if "Description" in f:
                descs.append((u["id"], f.pop("Description")))
            f["Last Modified"] = _now()
            for c, v in f.items():
                if c in COLUMNS[1:]:
                    data.append({"range": f"{TAB}!{_letter(COLUMNS.index(c))}{row}", "values": [[_cell(v)]]})
        if descs:
            set_descriptions(descs)
        with self._lock:
            for n in range(0, len(data), 1000):
                self._call("POST", f"{API}/{SHEET_ID}/values:batchUpdate",
                           json={"valueInputOption": "RAW", "data": data[n:n + 1000]})
        if missing:
            logger.warning(f"{len(missing)} job ids not found in the sheet: {missing[:5]}")
        self._rows = None
        return len(updates) - len(missing)

    # --- one-time set-up ---
    def setup(self):
        """Name the tab, write the header row, freeze it."""
        meta = self._call("GET", f"{API}/{SHEET_ID}", params={"fields": "sheets.properties"})
        first = meta["sheets"][0]["properties"]
        reqs = [{"updateSheetProperties": {"properties": {"sheetId": first["sheetId"], "title": TAB,
                                                          "gridProperties": {"frozenRowCount": 1}},
                                           "fields": "title,gridProperties.frozenRowCount"}}]
        self._call("POST", f"{API}/{SHEET_ID}:batchUpdate", json={"requests": reqs})
        self._call("PUT", f"{API}/{SHEET_ID}/values/{TAB}!A1:{LAST_COL}1", params={"valueInputOption": "RAW"},
                   json={"values": [COLUMNS]})
        return first["sheetId"]
