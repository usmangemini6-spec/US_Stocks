r"""
blockbuster_alerts.py - weekly BLOCKBUSTER check (2026-12-29). Read-only: changes nothing.

Reads two files from the live site's repository (or local copies):
  blockbuster_status.json   - the BLOCKBUSTER page as data (written by the PC pipeline, deployed)
  technicals/summary.json   - today's TECHNICAL readings (GitHub job, every weekday)
  technicals/changes.json   - TECHNICAL verdict flips with dates (same job)
and prints a short report:
  1  BUY SIGNALS   - PICK / PASSES BA stocks whose TECHNICAL is BUY or STRONG BUY (rule step 3 met)
  2  EXIT WARNINGS - PICK stocks with TECHNICAL SELL / STRONG SELL, cycle at/near peak or in a downturn,
                     or next-year EPS estimate falling
  3  THIS WEEK     - TECHNICAL verdict flips in the last 7 days for watchlist stocks
  4  CURRENT PICKS - the page's PICK list

Usage: python blockbuster_alerts.py               (fetches from GitHub)
       python blockbuster_alerts.py --local DIR   (DIR = the site folder, e.g. scripts\website\US_Stocks)
"""
import argparse
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta

RAW = "https://raw.githubusercontent.com/usmangemini6-spec/US_Stocks/main/"
BUY = {"BUY", "STRONG BUY"}
SELL = {"SELL", "STRONG SELL"}


def get(name, local):
    if local:
        p = os.path.join(local, *name.split("/"))
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    try:
        with urllib.request.urlopen(RAW + name, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", help="site folder instead of GitHub")
    a = ap.parse_args()
    status = get("blockbuster_status.json", a.local)
    tech = get("technicals/summary.json", a.local) or {}
    changes = (get("technicals/changes.json", a.local) or {}).get("changes", [])
    if not status:
        print("BLOCKBUSTER weekly check: blockbuster_status.json is not on the site yet - run "
              "RUN_ALL_US_Pipeline.bat 21-25 and DEPLOY_TO_GITHUB.bat once.")
        return 0
    st = tech.get("stocks", {})
    rows = status.get("stocks", [])
    def tv(t):
        return (st.get(t) or {}).get("verdict")
    out = [f"BLOCKBUSTER weekly check - {date.today():%d %b %Y}",
           f"(list built {status.get('built')}, TECHNICAL as of {tech.get('updated', 'unknown')})", ""]

    buys = [r for r in rows if r["label"] in ("PICK", "PASSES BA") and tv(r["t"]) in BUY]
    out.append("1) BUY SIGNALS (passes Business Analysis + TECHNICAL BUY):")
    out += [f"   - {r['t']}: {r['label']}, TECHNICAL {tv(r['t'])}, BA {r['ba']}, cycle {r['cycle']}, DIFF {r['diff']}"
            for r in buys] or ["   none"]

    exits = []
    for r in rows:
        if r["label"] != "PICK":
            continue
        why = []
        if tv(r["t"]) in SELL:
            why.append(f"TECHNICAL {tv(r['t'])}")
        if r.get("cycle") in ("peak", "downturn"):
            why.append(f"cycle {r['cycle']}")
        if r.get("eps_next_year") == "falling":
            why.append("next-year EPS estimate falling")
        if why:
            exits.append(f"   - {r['t']}: " + ", ".join(why))
    out += ["", "2) EXIT WARNINGS (current PICKs):"] + (exits or ["   none"])

    cutoff = (date.today() - timedelta(days=7)).isoformat()
    watch = {r["t"]: r["label"] for r in rows}
    flips = [c for c in changes if c.get("t") in watch and c.get("kind") == "Verdict flip" and c.get("date", "") >= cutoff]
    out += ["", "3) TECHNICAL CHANGES THIS WEEK (watchlist stocks):"]
    out += [f"   - {c['date']} {c['t']} ({watch[c['t']]}): {c['text']}" for c in flips] or ["   none"]

    picks = [r for r in rows if r["label"] == "PICK"]
    out += ["", "4) CURRENT PICKS: " + (", ".join(f"{r['t']} (TECHNICAL {tv(r['t']) or 'no reading yet'})" for r in picks) or "none")]
    out += ["", f"Watchlist {len(rows)}, passes Business Analysis {sum(r['label'] != 'WATCH' for r in rows)}, picks {len(picks)}.",
            "Before buying: read the stock's Business Analysis (demand driver, margins). Not financial advice."]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
