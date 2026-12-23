import type { Context, Config } from "@netlify/functions";
import { createSign } from "node:crypto";

// Jobs live in a Google Sheet since 18 Oct 2026 (replaced Airtable).
// The scraper writes one row per job; descriptions stay on the PC (descriptions.sqlite), not in the Sheet.
// ID of the jobs Google Sheet (the long ID in its URL), from the JOBS_SHEET_ID environment variable
const jobsSheetId = (): string => process.env.JOBS_SHEET_ID || Netlify.env.get("JOBS_SHEET_ID") || "";
const SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets";
const COLUMNS = ["ID", "Job Title", "Company", "Rating", "Status", "Source", "Location", "Salary", "URL", "Date Found",
  "Date Posted", "Keywords", "Seniority Match", "Rating Notes", "Flag Category", "Flag Note",
  "CV PDF Link", "Cover Letter PDF Link", "Materials Generated", "Last Modified"];

function json(body: unknown, status = 200): Response {
  // MUST be private/no-store — this endpoint is behind a password check, and
  // "public" caching let Netlify's edge CDN serve a cached response to ANY
  // request regardless of the x-dashboard-key header (found 06 Aug 2026).
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", "cache-control": "private, no-store" },
  });
}

function checkAuth(req: Request): Response | null {
  const dashboardPassword = process.env.DASHBOARD_PASSWORD || Netlify.env.get("DASHBOARD_PASSWORD");
  if (dashboardPassword && req.headers.get("x-dashboard-key") !== dashboardPassword) return json({ error: "Unauthorized" }, 401);
  return null;
}

async function getAccessToken(): Promise<string> {
  const clientEmail = process.env.GOOGLE_SERVICE_ACCOUNT_EMAIL || Netlify.env.get("GOOGLE_SERVICE_ACCOUNT_EMAIL");
  const rawKey = process.env.GOOGLE_PRIVATE_KEY || Netlify.env.get("GOOGLE_PRIVATE_KEY");
  if (!clientEmail || !rawKey) throw new Error("Missing GOOGLE_SERVICE_ACCOUNT_EMAIL or GOOGLE_PRIVATE_KEY");
  const now = Math.floor(Date.now() / 1000);
  const b64 = (s: string) => Buffer.from(s).toString("base64url");
  const unsigned = `${b64(JSON.stringify({ alg: "RS256", typ: "JWT" }))}.${b64(JSON.stringify({
    iss: clientEmail, scope: "https://www.googleapis.com/auth/spreadsheets",
    aud: "https://oauth2.googleapis.com/token", exp: now + 3600, iat: now,
  }))}`;
  const signer = createSign("RSA-SHA256");
  signer.update(unsigned);
  const jwt = `${unsigned}.${signer.sign(rawKey.replace(/\\n/g, "\n"), "base64url")}`;
  const resp = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: jwt }),
  });
  const data = await resp.json();
  if (!resp.ok) throw new Error(`Google token exchange failed: ${JSON.stringify(data)}`);
  return data.access_token;
}

export default async (req: Request, context: Context) => {
  const denied = checkAuth(req);
  if (denied) return denied;
  try {
    const token = await getAccessToken();
    const resp = await fetch(`${SHEETS_API}/${jobsSheetId()}/values/Jobs!A2:T?valueRenderOption=UNFORMATTED_VALUE`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return json({ error: `Google Sheets request failed (${resp.status})`, detail: await resp.text() }, 502);
    const data = await resp.json();
    const at = (row: any[], name: string) => row[COLUMNS.indexOf(name)] ?? "";
    const jobs = (data.values || []).filter((row: any[]) => row[0]).map((row: any[]) => {
      const rating = at(row, "Rating");
      return {
        id: String(at(row, "ID")),
        company: at(row, "Company"),
        role: at(row, "Job Title"),
        rating: typeof rating === "number" ? rating : rating !== "" && !isNaN(Number(rating)) ? Number(rating) : null,
        status: at(row, "Status"),
        source: at(row, "Source"),
        location: at(row, "Location"),
        salary: at(row, "Salary"),
        url: at(row, "URL"),
        dateFound: at(row, "Date Found"),
        datePosted: at(row, "Date Posted"),
        keywords: at(row, "Keywords"),
        notes: at(row, "Rating Notes"),
        flagCategory: at(row, "Flag Category"),
        flagNote: at(row, "Flag Note"),
      };
    });
    return json({ jobs, count: jobs.length, fetchedAt: new Date().toISOString() });
  } catch (err) {
    return json({ error: "Failed to reach Google Sheets", detail: String(err) }, 502);
  }
};

export const config: Config = {
  path: "/api/jobs",
};
