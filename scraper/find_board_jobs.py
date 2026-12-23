"""Scan company job boards that need no account (Greenhouse, Ashby, Lever, SmartRecruiters, Workable) for
London / UK entry-level roles that fit the user's targets, skipping anything already applied to or logged.
Run: python -X utf8 find_board_jobs.py  (prints candidates; add company slugs to SLUGS to widen the net)."""
import json, re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import requests
import applications as A

H = {"User-Agent": "Mozilla/5.0"}
SLUGS = """monzo gocardless cleo deliveroo octopusenergy multiverse truelayer tide zopa paddle thoughtmachine tractable synthesia
elevenlabs wayve ravelin primer yapily moneyfarm freetrade plum curve airwallex ebury yoti marshmallow hokodo payhawk pleo soldo
juro beamery cognism seedlegals gousto hellofresh farewill iwoca fundingcircle kroo chip nutmeg wealthify onfido signalai peak
lyst depop vinted bumble intercom pipedrive salesloft outreach gong hubspot sprinklr contentsquare amplitude mixpanel
algolia datadog mongodb elastic snowflake databricks confluent gitlab hashicorp twilio sendgrid stripe adyen checkout
revolut starlingbank moneybox lendable capitalontap allica oaknorth atombank tandem kriya sumup paysend wise remitly
klarna clearscore experian zilch laybuy divido ophelos uncapped clearbank railsr modulrfinance griffin form3 banked
ecologi pod pod-point bulb ovo octopus kraken kraken-technologies motorway cazoo zego bymiles cuvva superscript
marshmallow-insurance flock wefox lemonade digitalrisks onepoint9 bloomberg tradingview ig cmcmarkets plus500 etoro
gocompare moneysupermarket rightmove zoopla onthemarket purplebricks habito trussle mojo-mortgages
skyscanner trainline citymapper bolt uber lime voi tier dott freenow addisonlee
babbel duolingo busuu quizlet pearson kahoot
canva miro notion figma airtable asana monday smartsheet
deel remote oysterhr papaya-global rippling personio hibob cezanne
lightspeed toast square shopify ecwid bigcommerce
pattern spryker commercetools vtex scayle
ankorstore faire joor orderly marketplacer mirakl tradebyte channelengine linnworks
brightpearl veeqo shipbob shiphero huboo zencargo flexport beacon
peakon cultureamp lattice leapsome
gtmhub quantexa featurespace ripjar complyadvantage fenergo encompass
moneyhub snoop emma cleo-ai
improbable ninjatheory
oddbox gorillas getir zapp jokr weezy
sweatcoin strava whoop
attio hightouch census segment
productboard pendo walkme
unily simpplr
yulife thriva hometree bloomreach contentful dojo teya takepayments paymentsense rapyd planday unmind spendesk payfit qonto sennder forto moonpig papier patch bloomandwild zego luminance codat tink plaid ramp brex mercury vanta drata factorial lemlist apollo zoominfo 6sense clari highspot seismic showpad mindtickle aircall dialpad talkdesk sinch messagebird infobip braze iterable klaviyo attentive yotpo gorgias zendesk freshworks front kustomer trustpilot feefo bazaarvoice akeneo salsify productsup feedonomics rithum helium10 junglescout skai perpetua teikametrics flywheel stackline dataweave nielseniq circana kantar dunnhumby thg boohoo farfetch vestiaire grover raylo backmarket musicmagpie refurbed onbuy fruugo manomano wayfair ometria emarsys bluecore nosto searchspring clerkio constructor algolia-search shogun yieldify dynamic-yield optimizely abtasty kameleoon quantummetric fullstory hotjar similarweb semrush brandwatch meltwater talkwalker pulsar sprout hootsuite later dash-hudson sedex ecovadis sweep watershed normative greenly paysafe nuvei truelayer gocardless-careers cleo-ai monzo-careers yonder kroo-bank chase jpmorganchase moneycorp currencycloud equals ebury-careers
lusha seamlessai thoughtspot sisense dataiku alteryx collibra celonis uipath workato tray zapier make n8n rokt thetradedesk criteo taboola outbrain permutive gwi yext mentionme awin partnerize skimlinks captify lendinvest tymit monese bud satago previse coadjute landbay wagestream salaryfinance uswitch comparethemarket manypets napo huel grind allplants mindfulchef gymshark thirdfort cleanlink hopin tessian beam paysafecard bankingcircle verto kantox payoneer marqeta thunes nium rapydnet ecommpay checkoutcom truelayerltd vitesse banxa bitpanda kraken-digital gemini coinbase blockchain luno ledger paxos bench xero sage freeagent dext pleo-careers spendesk-careers soldo-careers moss yokoy payhawk-careers juniper personio-careers workable greenhouse lever ashby gem hirevue beamery-careers hopper tide-careers 
zepz mollie worldremit clearco pennylane swan bunq n26 vivid traderepublic scalable lightyear wealthsimple robinhood public stake trading212 bitstamp okx bybit ripple consensys chainalysis elliptic fireblocks copper zodia archax dropbox docusign zoom atlassian clickup wrike box okta cloudflare newrelic dynatrace splunk pagerduty sentry postman github jetbrains vercel netlify supabase cockroachlabs redis neo4j couchbase clickhouse fivetran dbtlabs airbyte montecarlo hex sigmacomputing accurx elvie flohealth numan manual zava pharmacy2u healthhero lantum patchwork cera birdie pinterest reddit spotify soundcloud linktree squarespace wix yelp tripadvisor airbnb doordash instacart glovo wolt gocardless1 pleo1 lendable1 tessian1 cytora artificiallabs ondo pensionbee nested habito1 bricklane goodlord fixflo arthuronline vouch peopleforce workrise hackajob otta welcometothejungle cord multiverse1 makersacademy codeclan ometria1 brandwatch1 deliveroo1 citizensadvice 
""".split()

TARGET = re.compile(r"\b(sales development|business development (representative|executive|associate)|\bSDR\b|\bBDR\b|graduate|"
                    r"junior|entry|associate|analyst|account executive|account manager|operations (associate|executive|analyst|coordinator)|"
                    r"commercial (analyst|associate|executive)|customer success (associate|executive)|partnerships (associate|executive)|"
                    r"growth (associate|executive)|trainee|apprentice)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr\.?|lead|head|director|manager|principal|staff|vp|chief|engineer|developer|scientist|"
                    r"designer|architect|counsel|lawyer|solicitor|nurse|doctor|accountant|intern|internship|placement|"
                    r"year in industry|summer|phd|masters)\b", re.I)
PLACE = re.compile(r"london|united kingdom|\buk\b|remote.*(uk|emea|europe)|england", re.I)

def boards(s):
    out = []
    tries = [
        (f"https://boards-api.greenhouse.io/v1/boards/{s}/jobs", lambda j: [(x["title"], (x.get("location") or {}).get("name", ""), x["absolute_url"]) for x in j.get("jobs", [])]),
        (f"https://api.ashbyhq.com/posting-api/job-board/{s}", lambda j: [(x["title"], x.get("location") or "", x["jobUrl"]) for x in j.get("jobs", [])]),
        (f"https://api.lever.co/v0/postings/{s}?mode=json", lambda j: [(x["text"], (x.get("categories") or {}).get("location", ""), x["hostedUrl"]) for x in (j if isinstance(j, list) else [])]),
        (f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100", lambda j: [(x["name"], (x.get("location") or {}).get("city", "") or "", f"https://jobs.smartrecruiters.com/{s}/{x['id']}") for x in j.get("content", [])]),
        (f"https://apply.workable.com/api/v1/widget/accounts/{s}", lambda j: [(x["title"], f"{x.get('city','')} {x.get('country','')}", x["url"]) for x in j.get("jobs", [])]),
    ]
    for url, parse in tries:
        try:
            r = requests.get(url, headers=H, timeout=12)
            if r.status_code == 200:
                out += [(s, t, loc, u) for t, loc, u in parse(r.json())]
        except Exception:
            pass
    return out

if __name__ == "__main__":
    log = A._load_log()
    logged_urls = {v.get("url", "") for v in log.values()}
    earlier = A.earlier_applications()
    now = datetime.now(timezone.utc)
    with ThreadPoolExecutor(16) as ex:
        found = [x for res in ex.map(boards, dict.fromkeys(SLUGS)) for x in res]
    seen = set()
    for s, t, loc, u in found:
        if not (TARGET.search(t) and not SENIOR.search(t) and PLACE.search(loc or "")) or u in logged_urls or (s, t) in seen:
            continue
        seen.add((s, t))
        v, why = A.match_earlier(s, t, earlier, now)
        if v == "skip":
            continue
        print(f"{s} | {t[:70]} | {loc[:30]} | {u}{' | FLAG ' + why if why else ''}")
