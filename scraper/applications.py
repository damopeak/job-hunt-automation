"""Earlier applications: has this company + role already been applied to?

Used by find_board_jobs.py and find_open_ats.py to skip roles applied to in the last ~3 months. Reads the
application tracker Google Sheet (tab "Assignments" plus its "Daily Changes Log" for first-applied dates) with the
same service account as jobs_store.py, and the local apply_log.json of jobs already handled.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).parent
LOG = ROOT / "apply_log.json"            # job id -> {"at", "outcome", "note", "company", "role", "url"}
load_dotenv(ROOT / ".env")


def _load_log():
    try:
        return json.loads(LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ---------- Earlier applications (22 Oct 2026) ----------
TRACKER_SHEET = os.getenv("TRACKER_SHEET_ID", "")   # the application tracker Google Sheet (set in .env)
LOOKBACK_DAYS = 92
_GENERIC = {"graduate", "programme", "program", "scheme", "junior", "entry", "level", "trainee", "the", "and", "of", "for",
            "in", "uk", "london", "remote", "hybrid", "2025", "2026", "2027", "2028", "role", "a", "to", "with", "sept",
            "september", "intake", "autumn", "spring", "summer", "&", "-", "i", "ii", "iii"}
_CO_STOP = {"ltd", "limited", "llp", "plc", "uk", "group", "the", "recruitment", "international", "inc", "co", "llc"}


def _co(s):
    return " ".join(w for w in re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).split() if w not in _CO_STOP)


def _role_words(s):
    return {w for w in re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).split() if w not in _GENERIC}


def earlier_applications():
    """Every application in the tracker Sheet with its first logged date (None if the log has no entry)."""
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account
    cred = service_account.Credentials.from_service_account_file(str(ROOT / "google_service_account.json"),
                                                                 scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    cred.refresh(Request())
    h = {"Authorization": f"Bearer {cred.token}"}
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{TRACKER_SHEET}/values/"
    rows = requests.get(base + "Assignments!A2:E3000", headers=h, timeout=60).json().get("values", [])
    logrows = requests.get(base + "'Daily Changes Log'!A2:D5000", headers=h, timeout=60).json().get("values", [])
    first = {}
    for lr in logrows:
        if len(lr) >= 3:
            try:
                d = datetime.strptime(lr[0].strip(), "%d-%m-%Y").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            k = (_co(lr[1]), lr[2].strip().lower())
            first[k] = min(first.get(k, d), d)
    out = []
    for r in rows:
        if len(r) >= 2 and r[0].strip():
            out.append({"company": r[0], "role": r[1], "status": r[2] if len(r) > 2 else "",
                        "date": first.get((_co(r[0]), r[1].strip().lower()))})
    return out


def match_earlier(company, role, earlier, now=None):
    """('skip', reason) when the same company + a similar role was applied to within ~3 months (or on an
    unknown date), ('flag', note) when only the company matches, else (None, None)."""
    now = now or datetime.now(timezone.utc)
    c, rw = _co(company), _role_words(role)
    cw = set(c.split())

    def same(other):
        ow = set(_co(other).split())
        small = cw if len(cw) <= len(ow) else ow
        # whole words only ("M Group" must not match "Atomic", "ICE" must not match "Office Angels")
        return bool(cw and ow) and (cw <= ow or ow <= cw) and any(len(w) >= 3 for w in small)

    same_co = [e for e in earlier if same(e["company"])]
    for e in same_co:
        ew = _role_words(e["role"])
        similar = rw and ew and (rw <= ew or ew <= rw or len(rw & ew) / len(rw | ew) >= 0.5)
        if similar and (e["date"] is None or e["date"] >= now - timedelta(days=LOOKBACK_DAYS)):
            when = e["date"].strftime("%d %b %Y") if e["date"] else "date not logged"
            return "skip", f"already applied: {e['company']} | {e['role']} ({e['status']}, {when})"
    if same_co:
        e = same_co[0]
        return "flag", f"earlier application at this company: {e['role']} ({e['status']})"
    return None, None
