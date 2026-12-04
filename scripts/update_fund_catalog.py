"""Daily GBP NAV catalogue. Run only for sources with documented reuse permission.
No user accounts, balances, holdings or quantities are accessed."""
import datetime as dt
import json
import pathlib
import os
import re
import urllib.request
import urllib.parse
import math
import html

OUT=pathlib.Path("fund-prices.json")
VANGUARD=[
 ("GB00B59G4Q73","Vanguard Developed World ex-UK GBP Acc","Equity Index Fund","https://www.vanguard.co.uk/professional/product/fund/equity/9210/ftse-developed-world-ex-uk-equity-index-fund-acc"),
 ("GB00B5B71Q71","Vanguard US Equity Index GBP Acc","Equity Index Fund","https://www.vanguard.co.uk/professional/product/fund/equity/9218/us-equity-index-fund-gbp-acc"),
 ("GB00B4PQW151","Vanguard LifeStrategy 80% GBP Acc","LifeStrategy","https://www.vanguard.co.uk/professional/product/fund/lifestrategy/9244/lifestrategy-80-equity-fund-gbp-acc"),
 ("GB00B3TYHH97","Vanguard LifeStrategy 60% GBP Acc","LifeStrategy","https://www.vanguard.co.uk/professional/product/fund/lifestrategy/9241/lifestrategy-60-equity-fund-accumulation-shares"),
]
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
def fetch(url,token=""):
    if urllib.parse.urlsplit(url).scheme!="https":raise ValueError("HTTPS required")
    headers={"Accept":"application/json,text/html","User-Agent":"Folioo authorized NAV updater"}
    if token:headers["Authorization"]="Bearer "+token
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=30) as r:
        data=r.read(16*1024*1024+1)
        if len(data)>16*1024*1024:raise ValueError("Feed too large")
        return data.decode("utf-8")
def main():
    today=dt.date.today()
    old=json.loads(OUT.read_text()) if OUT.exists() else {"format":"folioo-fund-nav-v1","quotes":{}}
    quotes=old["quotes"]; incoming={}; attempted=False; failures=0
    if os.getenv("VANGUARD_NAV_APPROVED")=="true":
        attempted=True
        for isin,name,identity,url in VANGUARD:
            try:incoming[isin]=parse_vanguard(fetch(url),isin,name,identity,url,today)
            except Exception as e:
                failures+=1
                print("No confirmed recent price:",isin,type(e).__name__)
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
    if not attempted:
        print("No additional approved sources configured; existing catalogue unchanged.")
        return
    if not incoming:raise ValueError("No verified current prices; retaining previous catalogue")
    for isin,q in incoming.items():
        if q["date"]>=quotes.get(isin,{}).get("date",""):quotes[isin]=q
    OUT.write_text(json.dumps({"format":"folioo-fund-nav-v1","quotes":quotes},indent=2,sort_keys=True)+"\n")
    print("Verified",len(incoming),"prices;",failures,"rejected or unavailable")
if __name__=="__main__":
    main()
