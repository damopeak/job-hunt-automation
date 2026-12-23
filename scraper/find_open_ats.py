"""Find London jobs (rated 7+, last 30 days, not applied or logged) whose employer posts on a no-account ATS (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Pinpoint, Recruitee, BambooHR). Run: python -X utf8 find_open_ats.py (takes ~15 min)."""
import json, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import requests
import jobs_store as J, applications as A

H = {"User-Agent": "Mozilla/5.0"}
rows = J.JobStore().rows()
log = A._load_log()
earlier = A.earlier_applications()
now = datetime.now(timezone.utc)
cut = (now - timedelta(days=30)).strftime("%Y-%m-%d")
FAR = r"manchester|birmingham|leeds|bristol|glasgow|edinburgh|cardiff|newcastle|nottingham|sheffield|liverpool|belfast|aberdeen|leicester|coventry|ireland|dublin|scotland|wales|york|hull|derby|exeter|plymouth|norwich|southampton|portsmouth|bath|oxford|cambridge|swindon|northampton|milton keynes|reading|basingstoke|guildford|brighton|crawley|ipswich|chelmsford|luton|watford"

cands = []
for r in rows:
    if r.get("Status") != "Not applied" or r["ID"] in log:
        continue
    try:
        rt = float(r.get("Rating") or 0)
    except ValueError:
        rt = 0
    if rt < 7 or (r.get("Date Found") or "")[:10] < cut:
        continue
    loc = r.get("Location") or ""
    if not re.search(r"london|remote|united kingdom|^uk$", loc, re.I) or re.search(FAR, loc, re.I):
        continue
    v, why = A.match_earlier(r["Company"], r["Job Title"], earlier, now)
    if v == "skip":
        continue
    cands.append(r)

def slugs(name):
    n = re.sub(r"\b(ltd|limited|plc|llp|uk|group|the|inc|in the uk|recruitment)\b", "", name.lower())
    a = re.sub(r"[^a-z0-9]", "", n)
    b = re.sub(r"[^a-z0-9]+", "-", n).strip("-")
    full = re.sub(r"[^a-z0-9]", "", name.lower())
    return list(dict.fromkeys([a, b, full]))

def words(t):
    return set(re.findall(r"[a-z]{3,}", t.lower())) - {"the", "and", "for", "with", "graduate", "london"}

def probe(r):
    title_w = words(r["Job Title"])
    hits = []
    for s in slugs(r["Company"]):
        if not s:
            continue
        tries = [
            ("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs", lambda j: [(x["title"], x["absolute_url"]) for x in j.get("jobs", [])]),
            ("lever", f"https://api.lever.co/v0/postings/{s}?mode=json", lambda j: [(x["text"], x["hostedUrl"]) for x in (j if isinstance(j, list) else [])]),
            ("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{s}", lambda j: [(x["title"], x["jobUrl"]) for x in j.get("jobs", [])]),
            ("smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100", lambda j: [(x["name"], f"https://jobs.smartrecruiters.com/{s}/{x['id']}") for x in j.get("content", [])]),
            ("workable", f"https://apply.workable.com/api/v1/widget/accounts/{s}", lambda j: [(x["title"], x["url"]) for x in j.get("jobs", [])]),
            ("pinpoint", f"https://{s}.pinpointhq.com/postings.json", lambda j: [(x["title"], x["url"]) for x in j.get("data", [])]),
            ("recruitee", f"https://{s}.recruitee.com/api/offers/", lambda j: [(x["title"], x["careers_url"]) for x in j.get("offers", [])]),
            ("bamboohr", f"https://{s}.bamboohr.com/careers/list", lambda j: [(x["jobOpeningName"], f"https://{s}.bamboohr.com/careers/{x['id']}") for x in j.get("result", [])]),
        ]
        for ats, url, parse in tries:
            try:
                resp = requests.get(url, headers=H, timeout=12)
                if resp.status_code != 200:
                    continue
                for t, u in parse(resp.json()):
                    tw = words(t)
                    if title_w and len(tw & title_w) / max(1, len(title_w)) >= 0.6:
                        hits.append((ats, t, u))
            except Exception:
                pass
        if hits:
            break
    return r, hits

with ThreadPoolExecutor(12) as ex:
    res = list(ex.map(probe, cands))
print(f"{len(cands)} London candidates probed")
for r, hits in res:
    if hits:
        ats, t, u = hits[0]
        print(f"{r['ID']} | {r['Rating']} | {r['Company']} | {r['Job Title'][:60]} | {ats} | {t[:60]} | {u}")
