"""Fetch the published GBP NAV for the exact Vanguard fund. No account data."""
import datetime as dt
import html
import json
import pathlib
import re
import urllib.request

URL = "https://www.vanguard.co.uk/professional/product/fund/equity/8617/ftse-global-all-cap-index-fund-gbp-acc"
ISIN = "GB00BD3RZ582"
OUT = pathlib.Path("fund-price.json")
def parse_nav(page):
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"\s+", " ", text)
    if ISIN not in text or "FTSE Global All Cap Index Fund" not in text:
        raise ValueError("Unexpected fund identity")
    section = re.split(r"Historical Prices", text, flags=re.I)[-1]
    match = re.search(r"Date\s+NAV\s*\(GBP\)\s*(\d{1,2}\s+[A-Za-z]{3,4}\s+\d{4})\s*£\s*([\d,]+\.\d+)", section, re.I)
    if not match:
        raise ValueError("Historical GBP NAV not found; refusing to guess")
    raw = re.sub(r"\bSept\b", "Sep", match[1])
    date = dt.datetime.strptime(raw, "%d %b %Y").date()
    nav = float(match[2].replace(",", ""))
    if not (0 < nav < 100000) or not (dt.date.today()-dt.timedelta(days=7) <= date <= dt.date.today()):
        raise ValueError("Invalid or stale NAV")
    return {"isin": ISIN, "currency": "GBP", "nav": nav, "date": date.isoformat(), "source": URL}
def main():
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "Folioo daily fund price tracker", "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=25) as response:
            quote = parse_nav(response.read().decode("utf-8", errors="replace"))
    except Exception:
        # The public fund page may require browser rendering.
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            page.get_by_text("Historical Prices", exact=True).first.wait_for(timeout=45000)
            quote = parse_nav(page.content())
            browser.close()
    if OUT.exists():
        previous = json.loads(OUT.read_text())
        if previous.get("date", "") > quote["date"]:
            raise ValueError("Refusing to replace a newer quote")
    OUT.write_text(json.dumps(quote, indent=2) + "\n")
    print("Published NAV", quote["date"], quote["nav"])
if __name__ == "__main__":
    main()
