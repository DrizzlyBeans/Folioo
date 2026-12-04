"""Publish only public UK HPI regional index data; no user data is read."""
import csv
import datetime as dt
import io
import json
import math
import pathlib
import urllib.request
import urllib.error
REGIONS = {"United Kingdom", "England", "North West", "North East",
           "Yorkshire and The Humber", "East Midlands", "West Midlands",
           "East of England", "London", "South East", "South West",
           "Scotland", "Wales", "Northern Ireland"}
URL = "https://publicdata.landregistry.gov.uk/market-trend-data/house-price-index-data/Indices-{month}.csv"
def parse(raw):
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    if not rows.fieldnames or not {"RegionName", "Date", "Index"}.issubset(rows.fieldnames):
        raise ValueError("Unexpected HPI columns")
    regions = {}
    for row in rows:
        region = row["RegionName"].strip()
        if region.casefold() == "yorkshire and the humber":
            region = "Yorkshire and The Humber"
        if region not in REGIONS:
            continue
        date = None
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y-%m"):
            try:
                date = dt.datetime.strptime(row["Date"].strip(), fmt).date()
                break
            except ValueError:
                pass
        try:
            value = float(row["Index"])
        except (ValueError, TypeError):
            continue
        if date and math.isfinite(value) and value > 0 and date <= dt.date.today():
            regions.setdefault(region, {})[date.strftime("%Y-%m")] = value
    if not REGIONS.issubset(regions) or any(len(v) < 12 for v in regions.values()):
        raise ValueError("Incomplete regional index series")
    return regions
def main():
    today = dt.date.today()
    out = pathlib.Path("property-index.json")
    for offset in range(1, 8):
        n = today.year * 12 + today.month - 1 - offset
        month = f"{n // 12:04d}-{n % 12 + 1:02d}"
        url = URL.format(month=month)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Folioo public HPI feed/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response:
                regions = parse(response.read())
            latest = max(regions["United Kingdom"])
            if out.exists() and json.loads(out.read_text()).get("latest", "") > latest:
                return
            out.write_text(json.dumps({"source": url, "latest": latest, "regions": regions}, separators=(",", ":")) + "\n")
            print("Public HPI feed updated:", latest)
            return
        except (OSError, ValueError, KeyError) as exc:
            print(month, str(exc))
    raise SystemExit("No valid recent HPI file found; retaining previous data")
if __name__ == "__main__":
    main()
