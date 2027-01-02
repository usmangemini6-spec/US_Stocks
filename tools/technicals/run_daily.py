r"""
run_daily.py - daily technical update, run by .github/workflows/technicals_daily.yml after the US close.
Plain Python on GitHub: no AI, no Claude tokens, no PC needed.

Input : technicals/universe.json    - the Strategy 1-4 + Preferred (Shortlisted) tickers, written by the
                                      PC pipeline (export_technical_universe.py) and deployed with the site.
Prices: Yahoo first, Stooq if Yahoo fails (tools/technicals/fetch.py); SPY as the relative-strength benchmark.
Output: technicals/data/<TICKER>.json - bars to draw (daily and weekly ~5 years; the daily chart opens on the last 1 year) + the engine's
                                        reading for each timeframe; drawn by technicals/chart.js on the stock page.
        technicals/summary.json      - per ticker: TECHNICAL verdict (Daily), Tech Score, close, patterns.
                                       Read by the Strategy 1-4 and Preferred pages for the TECHNICAL column.
        technicals/changes.json      - last 60 days of changes: verdict flips, new / updated / gone patterns.

Usage: python tools/technicals/run_daily.py [--tickers AAPL,MSFT]    (run from the site root)
"""
import os
import sys
import json
import time
import argparse
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine           # noqa: E402
import fetch            # noqa: E402

SITE = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(SITE, "technicals")
DATA = os.path.join(OUT, "data")
UNIVERSE = os.path.join(OUT, "universe.json")
SUMMARY = os.path.join(OUT, "summary.json")
CHANGES = os.path.join(OUT, "changes.json")
BENCH = "SPY"
SHOW_DAILY = 1300       # daily bars stored: all ~5 years (same as weekly) so the chart can zoom out / scroll back; it OPENS on the last 1 year (chart.js)
SHOW_WEEKLY = 261       # weekly bars drawn (~5 years)
KEEP_CHANGE_DAYS = 60
DROP_KEYS = ("swing_pivots", "internal_pivots")   # engine internals not needed by the page


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj, indent=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=indent, separators=None if indent else (",", ":"))
    os.replace(tmp, path)


def compact_bars(bars, keep):
    return [[b["date"], b["open"], b["high"], b["low"], b["close"]] for b in bars[-keep:]]


def reading(a):
    return {k: v for k, v in a.items() if k not in DROP_KEYS}


def pattern_key(p):
    return f'{p["name"]}|{p["points"][0]["date"]}'


def diff(t, old, new, today):
    """Change lines for one ticker: verdict flip, new pattern, pattern state change, pattern gone."""
    out = []
    if not old:
        return out
    ov, nv = old.get("verdict"), new.get("verdict")
    if ov and nv and ov != nv:
        out.append({"date": today, "t": t, "kind": "Verdict flip",
                    "text": f"{engine.VERDICT_WORDS.get(ov, ov)} → {engine.VERDICT_WORDS.get(nv, nv)} (Daily)"})
    op = {pattern_key(p): p for p in old.get("patterns", [])}
    np_ = {pattern_key(p): p for p in new.get("patterns", [])}
    for k, p in np_.items():
        if k not in op:
            out.append({"date": today, "t": t, "kind": "New pattern",
                        "text": f'{p["name"]} {p["state"].lower()} (key level {p["key_level"]}, Daily)'})
        elif op[k]["state"] != p["state"]:
            out.append({"date": today, "t": t, "kind": "Pattern update",
                        "text": f'{p["name"]}: {op[k]["state"]} → {p["state"]} (Daily)'})
    for k, p in op.items():
        if k not in np_:
            out.append({"date": today, "t": t, "kind": "Pattern gone", "text": f'{p["name"]} no longer shown (Daily)'})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", help="comma-separated tickers (default: technicals/universe.json)")
    args = ap.parse_args()
    if args.tickers:
        tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    else:
        tickers = load(UNIVERSE, {}).get("tickers", [])
    if not tickers:
        print("No tickers (technicals/universe.json missing or empty) - nothing to do.")
        return

    bench = fetch.fetch(BENCH) or {}
    print(f"Benchmark {BENCH}: {len(bench.get('1d', []))} daily bars")
    old_summary = load(SUMMARY, {}).get("stocks", {})
    summary, changes_today, failed = {}, [], []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for i, t in enumerate(tickers, 1):
        try:
            px = fetch.fetch(t)
            if not px or len(px["1d"]) < 60:
                raise ValueError("no price data from Yahoo or Stooq")
            d = engine.analyse(px["1d"], bench.get("1d"))
            w = engine.analyse(px["1wk"], bench.get("1wk"))
            save(os.path.join(DATA, f"{t}.json"), {
                "t": t, "updated": today, "source": px["source"],
                "1d": {"bars": compact_bars(px["1d"], SHOW_DAILY), "a": reading(d)},
                "1wk": {"bars": compact_bars(px["1wk"], SHOW_WEEKLY), "a": reading(w)},
            })
            v = d.get("verdict", {})
            entry = {
                "verdict": v.get("verdict"), "words": v.get("words"), "tech_score": v.get("tech_score"),
                "timeframe": "Daily", "date": d.get("last_date"), "close": d.get("last_close"),
                "weekly_verdict": w.get("verdict", {}).get("verdict"),
                "patterns": [{"name": p["name"], "state": p["state"], "key_level": p["key_level"],
                              "target": p["target"], "points": p["points"][:1]} for p in d.get("patterns", [])],
            }
            summary[t] = entry
            changes_today += diff(t, old_summary.get(t), entry, today)
            print(f"[{i}/{len(tickers)}] {t}: {entry['verdict']} (score {entry['tech_score']}), "
                  f"{len(entry['patterns'])} pattern(s), source {px['source']}")
        except Exception as e:
            failed.append(t)
            if t in old_summary:
                summary[t] = old_summary[t]          # keep yesterday's reading rather than a blank cell
            print(f"[{i}/{len(tickers)}] {t}: FAILED ({type(e).__name__}: {e})")
        time.sleep(0.3)

    save(SUMMARY, {"updated": today, "timeframe": "Daily", "stocks": summary}, indent=1)
    log = load(CHANGES, {}).get("changes", [])
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_CHANGE_DAYS)).strftime("%Y-%m-%d")
    log = [c for c in log if c.get("date", "") >= cutoff and c.get("date") != today] + changes_today
    save(CHANGES, {"updated": today, "changes": log}, indent=1)
    print(f"\nDone: {len(tickers) - len(failed)} of {len(tickers)} tickers; {len(changes_today)} change(s) today.")
    if failed:
        print(f"Failed ({len(failed)}): {', '.join(failed)}")
    if len(failed) == len(tickers):
        sys.exit(1)                                   # every fetch failed: let the workflow show red


if __name__ == "__main__":
    main()
