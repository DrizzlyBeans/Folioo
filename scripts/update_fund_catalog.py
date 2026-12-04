"""Daily catalogue of individual publicly displayed fund price facts.
No user account data; no login, paywall or access-control bypass.
Check source terms and obtain permission where required before redistribution."""
import datetime as dt
import json
import pathlib
import os
import re
import urllib.request
import urllib.parse
import urllib.error
import urllib.robotparser
import math
import html

OUT=pathlib.Path("fund-prices.json")
VANGUARD=[
 ("GB00BZ82ZY13","Vanguard Global Emerging Markets Fund GBP Acc","Global Emerging Markets","https://www.vanguard.co.uk/professional/product/fund/equity/9413/global-emerging-markets-gbp-accumulation-shares"),
 ("GB00B59G4Q73","Vanguard Developed World ex-UK GBP Acc","Equity Index Fund","https://www.vanguard.co.uk/professional/product/fund/equity/9210/ftse-developed-world-ex-uk-equity-index-fund-acc"),
 ("GB00B5B71Q71","Vanguard US Equity Index GBP Acc","Equity Index Fund","https://www.vanguard.co.uk/professional/product/fund/equity/9218/us-equity-index-fund-gbp-acc"),
 ("GB00B4PQW151","Vanguard LifeStrategy 80% GBP Acc","LifeStrategy","https://www.vanguard.co.uk/professional/product/fund/lifestrategy/9244/lifestrategy-80-equity-fund-gbp-acc"),
 ("GB00B3TYHH97","Vanguard LifeStrategy 60% GBP Acc","LifeStrategy","https://www.vanguard.co.uk/professional/product/fund/lifestrategy/9241/lifestrategy-60-equity-fund-accumulation-shares"),
]
# Explicitly supported Vanguard share classes.
TARGET_VANGUARD = {"GB00B5B71Q71", "GB00B4PQW151", "GB00B3TYHH97", "GB00BZ82ZY13"}
FIDELITY = [
 ("GB00B0CNH163","L&G Global Technology Index Trust I GBP Acc","Global Technology Index Trust I Class Accumulation","https://www.fidelity.co.uk/factsheet-data/factsheet/GB00B0CNH163-legal--general-global-tech-index-i-acc/key-statistics"),
 ("GB00B0CNH387","L&G Global Health & Pharmaceuticals Index Trust I Acc","Global Health & Pharmaceuticals Index Trust I Class Accumulation","https://www.fidelity.co.uk/factsheet-data/factsheet/GB00B0CNH387-legal--general-glb-hlthpharm-ind-i-acc/performance"),
]
USER_AGENT="FoliooNAV/1.0"
ROBOTS={}
class AccessDenied(Exception):
    pass

def valid_isin(code):
    if not isinstance(code,str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",code):return False
    s="".join(str(ord(c)-55) if c.isalpha() else c for c in code)
    return sum((int(c)*2-9 if int(c)*2>9 else int(c)*2) if i%2 else int(c) for i,c in enumerate(reversed(s)))%10==0
def validated(isin,q,today):
    if not valid_isin(isin) or isin=="GB00BD3RZ582" or not isinstance(q,dict):raise ValueError("Invalid or reserved ISIN")
    date=dt.date.fromisoformat(q["date"])
    if not dt.timedelta(0)<=today-date<=dt.timedelta(days=7):raise ValueError("Stale or future date")
    nav=q["nav"]
    if q["currency"]!="GBP" or isinstance(nav,bool) or not isinstance(nav,(int,float)) or not math.isfinite(nav) or nav<=0:raise ValueError("Invalid GBP NAV")
    name=q["name"].strip()
    if not name or len(name)>200:raise ValueError("Invalid name")
    return {"name":name,"currency":"GBP","nav":nav,"date":date.isoformat(),"source":str(q.get("source","Authorized fund feed"))[:250]}
def parse_vanguard(page,isin,name,identity,url,today):
    text=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",page)))
    if isin not in text or identity not in text:raise ValueError("Unexpected fund identity")
    candidates=[]
    for section in re.split(r"Historical Prices",text,flags=re.I)[1:]:
        table=re.search(r"Date\s+NAV(?:\s+Price)?\s*\(GBP\)(.{0,4500})",section,re.I)
        if not table:continue
        for raw,price in re.findall(r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\s*£\s*([\d,]+\.\d+)",table[1]):
            raw=re.sub(r"\bSept\b","Sep",raw)
            for fmt in ("%d %b %Y","%d %B %Y"):
                try:date=dt.datetime.strptime(raw,fmt).date();break
                except ValueError:date=None
            if date and dt.timedelta(0)<=today-date<=dt.timedelta(days=7):candidates.append((date,float(price.replace(",",""))))
    if not candidates:raise ValueError("No current dated NAV")
    date,nav=max(candidates)
    return validated(isin,{"name":name,"nav":nav,"currency":"GBP","date":date.isoformat(),"source":url},today)
def parse_fidelity(page,isin,name,identity,url,today):
    # Strip markup and invisible script/style content; accept ordinary label punctuation.
    page=re.sub(r"<(script|style)\b[^>]*>.*?</\1>"," ",page,flags=re.I|re.S)
    text=re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",page))).strip()
    text=re.sub(r"[\u200b\u200e\u200f\ufeff]","",text)
    if not re.search(r"\bISIN\s*:?\s*"+re.escape(isin)+r"\b",text,re.I) or identity.lower() not in text.lower():
        raise ValueError("Unexpected fund/share class identity")
    m=re.search(r"Last\s+buy\s*/\s*sell\s+price\s*:?\s*([\d,]+(?:\.\d+)?)\s*(?:p\b|GBX\b)",text,re.I)
    d=re.search(r"Prices?\s+(?:updated\s+)?(?:as\s+at|as\s+of|on)\s*:?\s*(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})",text,re.I)
    c=re.search(r"Prices?\s+in\s*:?\s*GBX\b",text,re.I)
    if not m or not d or not c:
        # Bounded public labels only; no full page or credentials in logs.
        labels=[]
        for label in ("Last buy/sell price","Prices updated","Prices in"):
            hit=re.search(re.escape(label),text,re.I)
            if hit:labels.append(text[hit.start():hit.start()+85])
        raise ValueError("Missing dated GBX unit price (price=%s date=%s currency=%s): %s"%(bool(m),bool(d),bool(c)," | ".join(labels)))
    raw=re.sub(r"\bSept\b","Sep",d[1],flags=re.I)
    raw=re.sub(r"(\d)(?:st|nd|rd|th)\b",r"\1",raw,flags=re.I)
    date=None
    for fmt in ("%d %b %Y","%d %B %Y","%d/%m/%Y","%d-%m-%Y","%Y-%m-%d"):
        try:date=dt.datetime.strptime(raw,fmt).date();break
        except ValueError:pass
    if date is None:raise ValueError("Invalid price date")
    return validated(isin,{"name":name,"nav":float(m[1].replace(",",""))/100,"currency":"GBP","date":date.isoformat(),"source":url},today)

def check_robots(url):
    origin=urllib.parse.urlsplit(url)
    key=origin.scheme+"://"+origin.netloc
    if key not in ROBOTS:
        parser=urllib.robotparser.RobotFileParser()
        try:
            req=urllib.request.Request(key+"/robots.txt",headers={"User-Agent":USER_AGENT})
            with urllib.request.urlopen(req,timeout=15) as r:
                parser.parse(r.read(512*1024).decode("utf-8",errors="replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code not in (404,410):raise AccessDenied("Robots policy unavailable: HTTP "+str(e.code)) from e
            parser.parse(["User-agent: *","Disallow:"])
        ROBOTS[key]=parser
    if not ROBOTS[key].can_fetch(USER_AGENT,url):raise AccessDenied("Source robots policy disallows access")

def public_quote(parser,entry,today):
    isin,name,identity,url=entry
    check_robots(url)
    # Render ordinary public JavaScript only after a successful HTML response.
    # Never retry a denied/rate-limited request using browser automation.
    raw=fetch(url)
    try:return parser(raw,isin,name,identity,url,today)
    except ValueError as first:
        if re.search(r"access denied|captcha|verify you are human|just a moment",raw[:15000],re.I):
            raise AccessDenied("Public page requires access verification") from first
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                page=browser.new_page(user_agent=USER_AGENT)
                response=page.goto(url,wait_until="domcontentloaded",timeout=35000)
                if not response or not response.ok:raise AccessDenied("Browser did not receive public page")
                page.get_by_text("Historical Prices" if parser is parse_vanguard else "Last buy/sell price",exact=True).first.wait_for(timeout=20000)
                if parser is parse_vanguard:
                    page.wait_for_function(r"() => /Date\s+NAV(?:\s+Price)?\s*\(GBP\)/i.test(document.body.innerText)",timeout=20000)
                else:
                    page.wait_for_function(r"() => /Prices?\s+(?:updated\s+)?(?:as\s+at|as\s+of|on)\s*:?\s*\d/i.test(document.body.innerText)",timeout=20000)
                return parser(page.content(),isin,name,identity,url,today)
            finally:browser.close()

def fetch(url,token=""):
    if urllib.parse.urlsplit(url).scheme!="https":raise ValueError("HTTPS required")
    headers={"Accept":"application/json,text/html","User-Agent":USER_AGENT}
    if token:headers["Authorization"]="Bearer "+token
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=30) as r:
        data=r.read(16*1024*1024+1)
        if len(data)>16*1024*1024:raise ValueError("Feed too large")
        return data.decode("utf-8")
def main():
    today=dt.date.today()
    old=json.loads(OUT.read_text()) if OUT.exists() else {"format":"folioo-fund-nav-v1","quotes":{}}
    quotes=old["quotes"]; incoming={}; attempted=False; failures=0
    # The repository owner requested the same low-volume website extraction
    # used for Global All Cap. Publication is not evidence of a data licence.
    for parser,entries in ((parse_vanguard,[e for e in VANGUARD if e[0] in TARGET_VANGUARD]),(parse_fidelity,FIDELITY)):
        for entry in entries:
            isin=entry[0]
            attempted=True
            try:
                incoming[isin]=public_quote(parser,entry,today)
                print("Validated public quote:",isin,incoming[isin]["date"])
            except Exception as e:
                failures+=1
                print("No confirmed recent price:",isin,type(e).__name__,str(e)[:180])
    if os.getenv("FUND_NAV_FEED_APPROVED")=="true":
        attempted=True
        try:
            data=json.loads(fetch(os.environ["FUND_NAV_FEED_URL"],os.getenv("FUND_NAV_FEED_TOKEN","")))
            if data.get("format")!="folioo-fund-nav-v1" or not isinstance(data.get("quotes"),dict):raise ValueError("Unexpected feed format")
            for isin,q in data["quotes"].items():
                try:incoming[isin]=validated(isin,{**q,"source":"Administrator-authorized NAV feed"},today)
                except (ValueError,KeyError,TypeError):failures+=1
        except Exception as e:
            failures+=1
            print("Authorized feed failed:",type(e).__name__)
    if not attempted:return
    if not incoming:raise ValueError("No verified current prices; retaining previous catalogue")
    for isin,q in incoming.items():
        if q["date"]>=quotes.get(isin,{}).get("date",""):quotes[isin]=q
    OUT.write_text(json.dumps({"format":"folioo-fund-nav-v1","quotes":quotes},indent=2,sort_keys=True)+"\n")
    print("Verified",len(incoming),"prices;",failures,"rejected or unavailable")
if __name__=="__main__":
    main()
