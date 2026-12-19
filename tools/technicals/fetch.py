r"""
fetch.py - daily + weekly OHLC price history for the SAlgo technical engine (runs on GitHub).

Daily bars: 5 years from Yahoo (yfinance); if Yahoo fails, Stooq's free CSV (no key needed).
Weekly bars: 5 years from Yahoo; if that fails, built from the daily bars (week = Mon-Fri).
No AI, no tokens, no sign-ups.
"""
import io
import csv
import time
import urllib.request
from datetime import date, timedelta

YEARS = 5


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _bars_from_df(df):
    out = []
    for idx, row in df.iterrows():
        o, h, l, c = (_num(row.get(k)) for k in ("Open", "High", "Low", "Close"))
        if None in (o, h, l, c):
            continue
        v = _num(row.get("Volume")) or 0
        out.append({"date": str(idx.date()), "open": round(o, 4), "high": round(h, 4),
                    "low": round(l, 4), "close": round(c, 4), "volume": int(v)})
    return out


def from_yahoo(ticker, interval):
    import yfinance as yf
    sym = ticker.replace(".", "-")
    for attempt in range(2):
        try:
            df = yf.Ticker(sym).history(period=f"{YEARS}y", interval=interval, auto_adjust=False)
            bars = _bars_from_df(df)
            if bars:
                return bars
        except Exception as e:
            print(f"    {ticker} {interval}: Yahoo attempt {attempt + 1} failed: {e}")
        time.sleep(2)
    return None


def from_stooq(ticker):
    sym = ticker.replace(".", "-").lower() + ".us"
    d1 = (date.today() - timedelta(days=365 * YEARS + 10)).strftime("%Y%m%d")
    d2 = (date.today() + timedelta(days=1)).strftime("%Y%m%d")
    url = f"https://stooq.com/q/d/l/?s={sym}&d1={d1}&d2={d2}&i=d"
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
            out = []
            for r in csv.DictReader(io.StringIO(txt)):
                o, h, l, c = (_num(r.get(k)) for k in ("Open", "High", "Low", "Close"))
                if r.get("Date") and None not in (o, h, l, c):
                    out.append({"date": r["Date"], "open": o, "high": h, "low": l, "close": c,
                                "volume": int(_num(r.get("Volume")) or 0)})
            if out:
                return out
            return None
        except Exception as e:
            print(f"    {ticker}: Stooq attempt {attempt + 1} failed: {e}")
            time.sleep(3)
    return None


def weekly_from_daily(daily):
    """Monday-Friday weeks; the week's date is its Monday (same convention as Yahoo)."""
    from datetime import datetime
    weeks = []
    for b in daily:
        d = datetime.strptime(b["date"], "%Y-%m-%d").date()
        monday = d - timedelta(days=d.weekday())
        if weeks and weeks[-1]["date"] == str(monday):
            w = weeks[-1]
            w["high"] = max(w["high"], b["high"])
            w["low"] = min(w["low"], b["low"])
            w["close"] = b["close"]
            w["volume"] += b["volume"]
        else:
            weeks.append({"date": str(monday), "open": b["open"], "high": b["high"], "low": b["low"],
                          "close": b["close"], "volume": b["volume"]})
    return weeks


def fetch(ticker):
    """{"1d": [...], "1wk": [...], "source": "yahoo"|"stooq"} or None when no source answers."""
    daily = from_yahoo(ticker, "1d")
    source = "yahoo"
    if not daily:
        daily = from_stooq(ticker)
        source = "stooq"
    if not daily:
        return None
    weekly = from_yahoo(ticker, "1wk") if source == "yahoo" else None
    if not weekly:
        weekly = weekly_from_daily(daily)
    return {"1d": daily, "1wk": weekly, "source": source}
