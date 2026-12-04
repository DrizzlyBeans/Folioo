"""Public IEX HIST reference prices. No user information or API keys.
Data provided for free by IEX. See https://www.iex.io/legal/hist-data-terms.
Only regular-session last trades on IEX, not consolidated official closes.
"""
import collections
import datetime as dt
import gzip
import io
import json
import math
import pathlib
import re
import struct
import urllib.request
from zoneinfo import ZoneInfo

INDEX = "https://iextrading.com/api/1.0/hist"
OUT = pathlib.Path("stock-prices.json")
ET = ZoneInfo("America/New_York")
UTC = dt.timezone.utc

def request(url):
    if not url.startswith("https://"):
        raise ValueError("Expected HTTPS")
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent":"Folioo public historical data updater"}), timeout=60)

def packets(f):
    magic=f.read(4)
    formats={b"\xd4\xc3\xb2\xa1":"<",b"\xa1\xb2\xc3\xd4":">",b"\x4d\x3c\xb2\xa1":"<",b"\xa1\xb2\x3c\x4d":">"}
    if magic not in formats:
        raise ValueError("Unsupported capture format")
    order=formats[magic]
    header=f.read(20)
    if len(header)!=20 or struct.unpack_from(order+"I",header,16)[0]!=1:
        raise ValueError("Expected Ethernet PCAP")
    while True:
        h=f.read(16)
        if not h: return
        if len(h)!=16: raise ValueError("Truncated packet header")
        _,_,n,_=struct.unpack(order+"IIII",h)
        if n>65535: raise ValueError("Invalid packet length")
        b=f.read(n)
        if len(b)!=n: raise ValueError("Truncated packet")
        yield b

def udp_payload(b):
    if len(b)<42:return None
    eth=struct.unpack_from(">H",b,12)[0]
    p=14
    while eth in (0x8100,0x88a8):
        if len(b)<p+4:return None
        eth=struct.unpack_from(">H",b,p+2)[0];p+=4
    if eth!=0x0800 or len(b)<p+20 or b[p+9]!=17:return None
    h=(b[p]&15)*4
    if h<20 or len(b)<p+h+8 or struct.unpack_from(">H",b,p+6)[0]&0x3fff:return None
    p+=h
    size=struct.unpack_from(">H",b,p+4)[0]
    if size<8 or p+size>len(b):return None
    return b[p+8:p+size]

def decode(f,day):
    by_symbol=collections.defaultdict(lambda: collections.deque(maxlen=128))
    start=int(dt.datetime.combine(day,dt.time(9,30),ET).timestamp()*1e9)
    end=int(dt.datetime.combine(day,dt.time(16,0),ET).timestamp()*1e9)
    trade_count=0
    for packet in packets(f):
        payload=udp_payload(packet)
        if not payload or len(payload)<40 or payload[0]!=1 or struct.unpack_from("<H",payload,2)[0]!=0x8003:continue
        length,count=struct.unpack_from("<HH",payload,12)
        if len(payload)!=40+length:continue
        pos=40
        for _ in range(count):
            if pos+2>len(payload):raise ValueError("Truncated IEX message")
            n=struct.unpack_from("<H",payload,pos)[0];pos+=2
            msg=payload[pos:pos+n];pos+=n
            if len(msg)!=n:raise ValueError("Truncated IEX message body")
            if n!=38 or msg[0] not in (0x54,0x42):continue
            flag=msg[1];ts=struct.unpack_from("<Q",msg,2)[0]
            try:symbol=msg[10:18].decode("ascii").strip().replace(" ",".")
            except UnicodeDecodeError:continue
            if not re.fullmatch(r"[A-Z][A-Z0-9.-]{0,14}",symbol):continue
            size,price,trade_id=struct.unpack_from("<IQQ",msg,18)
            trades=by_symbol[symbol]
            if msg[0]==0x42:
                by_symbol[symbol]=collections.deque((x for x in trades if x[1]!=trade_id),maxlen=128)
            elif not flag&0x40 and start<=ts<=end and size>0 and price>0:
                if not any(x[1]==trade_id for x in trades):
                    trades.append((ts,trade_id,price));trade_count+=1
    prices={}
    for symbol,trades in by_symbol.items():
        if trades:
            ts,_,price=max(trades)
            prices[symbol]={"usd":price/10000,"date":dt.datetime.fromtimestamp(ts/1e9,UTC).isoformat().replace("+00:00","Z")}
    if len(prices)<500 or "AAPL" not in prices or "MSFT" not in prices or "SPY" not in prices:
        raise ValueError("Incomplete IEX capture: %s symbols, %s trades"%(len(prices),trade_count))
    return prices

def main():
    with request(INDEX) as response:
        idx=json.load(response)
    if not isinstance(idx,dict):raise ValueError("Unexpected IEX index")
    today=dt.datetime.now(ET).date()
    choices=[]
    for date,files in idx.items():
        try:day=dt.datetime.strptime(date,"%Y%m%d").date()
        except ValueError:continue
        if not dt.timedelta(0)<today-day<=dt.timedelta(days=7):continue
        if not isinstance(files,list):continue
        for entry in files:
            if str(entry.get("feed","")).upper()=="TOPS" and str(entry.get("version","")).startswith("1.6") and str(entry.get("link","")).endswith(".pcap.gz"):
                choices.append((day,entry["link"]))
    if not choices:raise ValueError("No recent TOPS 1.6 PCAP file in public index")
    day,url=max(choices)
    if OUT.exists():
        old=json.loads(OUT.read_text())
        if old.get("session","")>=day.isoformat():print("Already up to date",day);return
    print("Downloading IEX HIST session",day,flush=True)
    with request(url) as response, gzip.GzipFile(fileobj=response) as capture:
        prices=decode(io.BufferedReader(capture),day)
    with request("https://api.frankfurter.dev/v1/latest?base=USD&symbols=GBP") as response:
        fx=json.load(response)
    rate=float(fx["rates"]["GBP"]);fxday=dt.date.fromisoformat(fx["date"])
    if not math.isfinite(rate) or rate<=0 or not dt.timedelta(0)<=today-fxday<=dt.timedelta(days=7):raise ValueError("Invalid FX")
    output={"format":"folioo-iex-daily-v1","source":"IEX HIST regular-session last trade","session":day.isoformat(),"fxDate":fxday.isoformat(),"usdGbp":rate,"quotes":prices}
    OUT.write_text(json.dumps(output,separators=(",",":"),sort_keys=True)+"\n")
    print("Published",len(prices),"symbols for",day)
if __name__=="__main__":main()
