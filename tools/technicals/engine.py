r"""
engine.py - SAlgo technical engine. Plain Python, no AI, no tokens. Runs daily on GitHub
(tools/technicals/run_daily.py) for the Strategy 1-4 and Preferred (Shortlisted) stocks,
on DAILY and WEEKLY bars. One engine feeds both the charts and the TECHNICAL column, so the
S1/R1 on a chart is always the level the verdict uses.

What it reads from the price bars:
  * Market structure - BOS (Break of Structure) / CHoCH (Change of Character) at two scales:
      swing (pivot length 50, the big labels) and internal (pivot length 5, the small ones).
  * Strong / Weak High and Low - trailing extremes since the last swing pivot; in a bullish swing
    trend the top is a "Weak High" and the bottom a "Strong Low", in a bearish trend the reverse.
  * EQH / EQL - equal highs / lows: two 3-bar pivots within 0.1 x ATR(200).
  * Support / Resistance with test counts - turning points clustered within 0.5 x ATR(14), last
    500 bars; each turning point at a level is one test. S1-S3 below the close, R1-R3 above.
  * Channel over the current move (tightest parallel lines from the last swing pivot) and a
    support / resistance trendline (holding / broken).
  * Chart patterns - Double Top / Double Bottom, Head And Shoulders / Inverse, on major swings
    (a swing must reverse >= 3 x ATR(14) and >= 4%). Forming -> Confirmed (a close at least
    0.5 x ATR past the neckline; measured target) -> Target reached / Failed; finished patterns
    stay listed 20 bars.
  * Fibonacci - 0 / 23.6 / 38.2 / 50 / 61.8 / 100% of the main swing leg (largest of the last 4
    swing legs); "on level" when the close is within 0.5 x ATR of a level.
  * TECHNICAL verdict (daily bars feed the column): STRONG BUY / BUY / NEUTRAL / SELL / STRONG SELL.
      Blend of four families, each -1..+1: Trend 0.34 (close vs 50/200-day averages, 50 vs 200,
      50-day slope, swing + internal structure), Momentum 0.28 (RSI 14, MACD 12/26/9 vs signal,
      20-day change in ATR units), Volume 0.16 (OBV 20-day slope, 20-day money flow), 52-Week 0.14
      (position in the range). |blend| >= 0.25 = BUY/SELL; >= 0.55 while trending (ADX 14 >= 25)
      = STRONG. A daily close below S1 (bullish read) / above R1 (bearish read) = NEUTRAL.
      Tech Score 0-100: Trend 35, Momentum 25, Volume 15, 52-Week 10, Relative Strength vs SPY 15.
"""
import math
# ---------------- settings (agreed with the user, 2026-12) ----------------
SWING_LEN = 50
INTERNAL_LEN = 5
EQ_LEN = 3              # equal highs/lows confirmation bars
EQ_THRESHOLD = 0.1      # x ATR(200)
EQ_ATR_LEN = 200
SR_ATR_LEN = 14
SR_CLUSTER_ATR = 0.5    # pivots within 0.5 x ATR(14) are one level
SR_MIN_TESTS = 2        # a level needs at least this many tests to be shown
SR_MAX_LEVELS = 3       # S1-S3 / R1-R3
SR_LOOKBACK = 500       # only turning points from the last 500 bars (~2y daily; all of the ~5y weekly)
KEEP_STRUCTURE = 40     # most recent BOS/CHoCH events kept per scale
KEEP_EQUAL = 10


# ---------------- helpers ----------------
def atr(bars, length):
    """Wilder ATR, one value per bar (None until enough bars)."""
    out, prev_close, rma = [], None, None
    trs = []
    for i, b in enumerate(bars):
        tr = b["high"] - b["low"] if prev_close is None else max(
            b["high"] - b["low"], abs(b["high"] - prev_close), abs(b["low"] - prev_close))
        prev_close = b["close"]
        trs.append(tr)
        n = min(length, i + 1)
        if i + 1 < length:
            rma = sum(trs) / n          # warm-up: simple average of what we have
        elif i + 1 == length:
            rma = sum(trs[-length:]) / length
        else:
            rma = (rma * (length - 1) + tr) / length
        out.append(rma)
    return out


def pivots(bars, size):
    """Leg pivots: at bar i, if high[i-size] is above every high since, a bearish leg
    starts and bar i-size is a pivot HIGH; if low[i-size] is below every low since, a bullish leg
    starts and bar i-size is a pivot LOW. A pivot is only registered when the leg changes.
    Returns a list of (confirmed_at_index, pivot_index, 'high'|'low', level)."""
    out, leg = [], "bear"          # every leg starts as bearish, so the first leg change counts
    for i in range(size, len(bars)):
        j = i - size
        later = bars[j + 1:i + 1]
        new_leg = leg
        if bars[j]["high"] > max(b["high"] for b in later):
            new_leg = "bear"
        elif bars[j]["low"] < min(b["low"] for b in later):
            new_leg = "bull"
        if new_leg != leg:
            if new_leg == "bear":
                out.append((i, j, "high", bars[j]["high"]))
            else:
                out.append((i, j, "low", bars[j]["low"]))
        leg = new_leg
    return out


def structure(bars, size, exclude_levels=None):
    """BOS / CHoCH events for one pivot size. Returns (events, final_trend, pivot_list, state).
    exclude_levels: set of (index, kind) swing pivots - internal structure skips a pivot that is
    also a swing pivot."""
    piv = pivots(bars, size)
    by_bar = {}
    for p in piv:
        by_bar.setdefault(p[0], []).append(p)
    high = low = None            # current pivot dicts: {"level", "index", "crossed"}
    trend = None
    events = []
    for i, b in enumerate(bars):
        for _, j, kind, level in by_bar.get(i, []):
            if kind == "high":
                high = {"level": level, "index": j, "crossed": False}
            else:
                low = {"level": level, "index": j, "crossed": False}
        c = b["close"]
        if high and not high["crossed"] and c > high["level"] and i > high["index"]:
            if not (exclude_levels and (high["index"], "high") in exclude_levels):
                events.append({"type": "CHoCH" if trend == "bearish" else "BOS", "dir": "bullish",
                               "level": round(high["level"], 4), "from": bars[high["index"]]["date"], "date": b["date"]})
                trend = "bullish"
            high["crossed"] = True
        if low and not low["crossed"] and c < low["level"] and i > low["index"]:
            if not (exclude_levels and (low["index"], "low") in exclude_levels):
                events.append({"type": "CHoCH" if trend == "bullish" else "BOS", "dir": "bearish",
                               "level": round(low["level"], 4), "from": bars[low["index"]]["date"], "date": b["date"]})
                trend = "bearish"
            low["crossed"] = True
    return events, trend, piv


def strong_weak(bars, swing_piv, swing_trend):
    """Trailing top / bottom since the last swing pivot high / low, labelled Strong/Weak."""
    top = bottom = None
    piv_by_bar = {}
    for p in swing_piv:
        piv_by_bar.setdefault(p[0], []).append(p)
    for i, b in enumerate(bars):
        for _, j, kind, level in piv_by_bar.get(i, []):
            if kind == "high":
                top = {"level": level, "index": j}
                for k in range(j + 1, i + 1):       # bars between the pivot and its confirmation
                    if bars[k]["high"] > top["level"]:
                        top = {"level": bars[k]["high"], "index": k}
            else:
                bottom = {"level": level, "index": j}
                for k in range(j + 1, i + 1):
                    if bars[k]["low"] < bottom["level"]:
                        bottom = {"level": bars[k]["low"], "index": k}
        if top and b["high"] > top["level"]:
            top = {"level": b["high"], "index": i}
        if bottom and b["low"] < bottom["level"]:
            bottom = {"level": b["low"], "index": i}
    out = {}
    if top:
        out["top"] = {"label": "Strong High" if swing_trend == "bearish" else "Weak High",
                      "level": round(top["level"], 4), "date": bars[top["index"]]["date"]}
    if bottom:
        out["bottom"] = {"label": "Strong Low" if swing_trend == "bullish" else "Weak Low",
                         "level": round(bottom["level"], 4), "date": bars[bottom["index"]]["date"]}
    return out


def equal_highs_lows(bars, atr200):
    out = []
    last_high = last_low = None
    for _, j, kind, level in pivots(bars, EQ_LEN):
        tol = EQ_THRESHOLD * (atr200[j] or 0)
        if kind == "high":
            if last_high and abs(last_high[1] - level) < tol:
                out.append({"type": "EQH", "level": round(level, 4),
                            "date1": bars[last_high[0]]["date"], "date2": bars[j]["date"]})
            last_high = (j, level)
        else:
            if last_low and abs(last_low[1] - level) < tol:
                out.append({"type": "EQL", "level": round(level, 4),
                            "date1": bars[last_low[0]]["date"], "date2": bars[j]["date"]})
            last_low = (j, level)
    return out[-KEEP_EQUAL:]


def support_resistance(bars, piv_lists, atr14):
    """S1.. / R1..: cluster the swing + internal turning points (pivots) whose prices lie within
    0.5 x ATR(14) of each other (a cluster never spans more than 1 x ATR). Each turning point in a
    cluster is one "test" - price came to that level and reversed there - so a level that price
    merely chopped through does not pile up tests. Below the last close = support, above =
    resistance (an old resistance that price has risen above counts as support, and vice versa)."""
    if not bars:
        return {"support": [], "resistance": []}
    a = atr14[-1] or 0
    if a <= 0:
        return {"support": [], "resistance": []}
    seen, raw = set(), []
    first = len(bars) - SR_LOOKBACK
    for lst in piv_lists:
        for p in lst:
            if p[1] >= first and (p[1], p[2]) not in seen:          # same bar can be a swing AND an internal pivot
                seen.add((p[1], p[2]))
                raw.append((p[3], p[1]))
    raw.sort()
    clusters = []
    for lv, idx in raw:
        if clusters and lv - clusters[-1][-1][0] <= SR_CLUSTER_ATR * a and lv - clusters[-1][0][0] <= 2 * SR_CLUSTER_ATR * a:
            clusters[-1].append((lv, idx))
        else:
            clusters.append([(lv, idx)])
    last_close = bars[-1]["close"]
    levels = []
    for cl in clusters:
        if len(cl) < SR_MIN_TESTS:
            continue
        lv = sum(x[0] for x in cl) / len(cl)
        levels.append({"level": round(lv, 2), "tests": len(cl), "last_test": bars[max(x[1] for x in cl)]["date"]})
    sup = sorted([l for l in levels if l["level"] < last_close], key=lambda l: -l["level"])[:SR_MAX_LEVELS]
    res = sorted([l for l in levels if l["level"] > last_close], key=lambda l: l["level"])[:SR_MAX_LEVELS]
    for n, l in enumerate(sup, 1):
        l["name"] = f"S{n}"
    for n, l in enumerate(res, 1):
        l["name"] = f"R{n}"
    return {"support": sup, "resistance": res}


# ---------------- Phase 3: channel + trendlines ----------------
CH_MIN_BARS = 40        # a channel covers at least this many bars
CH_FALLBACK_BARS = 120  # used when no swing pivot is far enough back
CH_FLAT_ATR = 1.5       # midline moving less than 1.5 x ATR over the channel = sideways
LINE_TOUCH_ATR = 0.35   # a pivot within 0.35 x ATR(14) of a line counts as a touch
TL_LOOKBACK = 250       # trendline anchors are searched in the last 250 bars


def channel(bars, sw_piv, in_piv, atr14):
    """Parallel price channel over the current move.
    Starts at the most recent swing pivot at least CH_MIN_BARS old (the start of the current
    leg). The lines are the TIGHTEST pair of parallel lines holding every high and low in the
    window, so they rest on real turning points (a regression channel floated above the highs)."""
    n = len(bars)
    if n < CH_MIN_BARS + 2:
        return None
    a = atr14[-1] or 0
    starts = [p[1] for p in sw_piv if p[1] <= n - CH_MIN_BARS]
    s = starts[-1] if starts else max(0, n - CH_FALLBACK_BARS)
    xs = list(range(s, n))
    # Tightest parallel channel: candidate slopes come from every pair of turning points in the
    # window (pivot highs with pivot highs, lows with lows, plus the window's start bar); for each
    # slope the channel is the narrowest band holding every high and low; keep the narrowest.
    hi_pts = [(j, lv) for _, j, k, lv in in_piv if k == "high" and j >= s]
    lo_pts = [(j, lv) for _, j, k, lv in in_piv if k == "low" and j >= s]
    hi_pts.append((s, bars[s]["high"]))
    lo_pts.append((s, bars[s]["low"]))
    hi_pts.append(max(((i, bars[i]["high"]) for i in xs), key=lambda p: p[1]))
    lo_pts.append(min(((i, bars[i]["low"]) for i in xs), key=lambda p: p[1]))
    cands = set()
    for pts in (hi_pts, lo_pts):
        for i1 in range(len(pts)):
            for i2 in range(i1 + 1, len(pts)):
                (ja, va), (jb, vb) = pts[i1], pts[i2]
                if jb != ja:
                    cands.add((vb - va) / (jb - ja))
    if not cands:
        cands = {0.0}
    best = None
    for sl in cands:
        uo = max(bars[i]["high"] - sl * i for i in xs)
        lo = min(bars[i]["low"] - sl * i for i in xs)
        if best is None or uo - lo < best[0]:
            best = (uo - lo, sl, uo, lo)
    _, slope, up_c, lo_c = best
    upper = lambda i: up_c + slope * i
    lower = lambda i: lo_c + slope * i
    move = slope * (n - 1 - s)
    kind = "sideways" if a and abs(move) < CH_FLAT_ATR * a else ("rising" if move > 0 else "falling")
    tol = LINE_TOUCH_ATR * a
    ups = sum(1 for _, j, k, lv in in_piv if k == "high" and j >= s and abs(lv - upper(j)) <= tol)
    los = sum(1 for _, j, k, lv in in_piv if k == "low" and j >= s and abs(lv - lower(j)) <= tol)
    last = n - 1
    width = upper(last) - lower(last)
    pos = (bars[last]["close"] - lower(last)) / width * 100 if width else None
    r = lambda v: round(v, 4)
    return {
        "type": f"{kind} channel",
        "start": bars[s]["date"], "end": bars[last]["date"],
        "upper": [r(upper(s)), r(upper(last))],
        "mid": [r((upper(s) + lower(s)) / 2), r((upper(last) + lower(last)) / 2)],
        "lower": [r(lower(s)), r(lower(last))],
        "slope_per_bar": r(slope),
        "upper_touches": ups, "lower_touches": los,
        "position_pct": round(pos, 1) if pos is not None else None,   # 0 = on the lower line, 100 = on the upper line
    }


def _trendline(bars, in_piv, kind, atr14):
    """Support line through two rising pivot lows (kind='low') or resistance line through two
    falling pivot highs (kind='high'): the latest pivot plus the most recent earlier pivot that
    gives a line no close violated between them. Extended to the last bar; 'broken' when a
    close after the second anchor went through it."""
    n = len(bars)
    a = atr14[-1] or 0
    pts = [(j, lv) for _, j, k, lv in in_piv if k == kind and j >= n - TL_LOOKBACK]
    if len(pts) < 2:
        return None
    tol = 0.1 * a
    j2, v2 = pts[-1]
    for j1, v1 in reversed(pts[:-1]):
        if (kind == "low" and v1 >= v2) or (kind == "high" and v1 <= v2):
            continue                       # support needs a higher low, resistance a lower high
        slope = (v2 - v1) / (j2 - j1)
        line = lambda i, j1=j1, v1=v1, slope=slope: v1 + slope * (i - j1)
        bad = any((bars[i]["close"] < line(i) - tol) if kind == "low" else (bars[i]["close"] > line(i) + tol)
                  for i in range(j1 + 1, j2))
        if bad:
            continue
        brk = next((i for i in range(j2 + 1, n)
                    if (bars[i]["close"] < line(i) - tol if kind == "low" else bars[i]["close"] > line(i) + tol)), None)
        touches = sum(1 for _, j, k, lv in in_piv if k == kind and j1 <= j and abs(lv - line(j)) <= LINE_TOUCH_ATR * a)
        return {
            "type": "support trendline" if kind == "low" else "resistance trendline",
            "start": bars[j1]["date"], "anchor2": bars[j2]["date"], "end": bars[n - 1]["date"],
            "y_start": round(v1, 4), "y_anchor2": round(v2, 4), "y_end": round(line(n - 1), 4),
            "touches": touches,
            "status": "broken" if brk is not None else "holding",
            "broken_on": bars[brk]["date"] if brk is not None else None,
        }
    return None


def trendlines(bars, in_piv, atr14):
    return [t for t in (_trendline(bars, in_piv, "low", atr14), _trendline(bars, in_piv, "high", atr14)) if t]


# ---------------- Phase 4: major swings, chart patterns, Fibonacci ----------------
ZZ_ATR = 1.5            # a pattern swing must reverse at least 1.5 x ATR(14) ...
ZZ_PCT = 0.04           # ... and at least 4% of the price (checked 2026-12-19 against the reference readings:
                        #     MU / AMD inverse H&S and LLY / GOOG double tops are only visible at this scale)
CONF_BUF = 0.5          # confirmed by a close at least 0.5 x ATR beyond the neckline, judged from the bar after the
                        # pattern appears (reference: MU broke out 16 Dec not 11 Dec; LLY still forming 0.3 ATR below)
BREAK_BUF = 0.5         # a confirmed pattern fails on a close back through the neckline by 0.5 x ATR
SHOW_DONE = 20          # finished (target reached / failed) patterns stay listed this many bars
PAT_LOOKBACK = 16       # patterns are looked for among the last 16 swings
CONF_SHOW = 60          # a confirmed pattern still running is shown up to 60 bars after confirmation
DT_MAX_HEIGHT = 0.25    # double top / bottom: height at most 25% of the price
HS_MAX_HEIGHT = 0.60    # head and shoulders: height at most 60% of the head price (MU / AMD reference patterns are tall)
HS_MIN_HEAD = 0.03      # the head must stand out at least 3% beyond the nearer shoulder
GAP_MIN, GAP_MAX = 8, 150   # bars between the two tops / bottoms
FIB_LEVELS = (0.0, 0.236, 0.382, 0.5, 0.618, 1.0)


def zigzag(bars, atr14):
    """Pattern swings: an extreme becomes a swing once price reverses from it by max(1.5 x ATR, 4%);
    "c" is the bar where that reversal happened (the swing is known from then on). The last,
    still-running extreme is added as a tentative swing; patterns use confirmed swings only.
    Returns [{"i", "kind": "H"|"L", "price", "tentative", "c"}]."""
    n = len(bars)
    if n < 3:
        return []
    out = []
    dirn = None
    hi_i = lo_i = 0
    for i in range(1, n):
        th = lambda k: max(ZZ_ATR * (atr14[k] or 0), ZZ_PCT * bars[k]["close"])
        if bars[i]["high"] >= bars[hi_i]["high"]:
            hi_i = i
        if bars[i]["low"] <= bars[lo_i]["low"]:
            lo_i = i
        if dirn in (None, "up") and bars[hi_i]["high"] - bars[i]["low"] >= th(i) and hi_i < i:
            if dirn is None or not out or out[-1]["kind"] != "H":
                out.append({"i": hi_i, "kind": "H", "price": bars[hi_i]["high"], "tentative": False, "c": i})
            dirn, lo_i = "down", i
        elif dirn in (None, "down") and bars[i]["high"] - bars[lo_i]["low"] >= th(i) and lo_i < i:
            if dirn is None or not out or out[-1]["kind"] != "L":
                out.append({"i": lo_i, "kind": "L", "price": bars[lo_i]["low"], "tentative": False, "c": i})
            dirn, hi_i = "up", i
        if dirn == "down" and bars[i]["low"] < bars[lo_i]["low"]:
            lo_i = i
        if dirn == "up" and bars[i]["high"] > bars[hi_i]["high"]:
            hi_i = i
    if dirn == "down":
        out.append({"i": lo_i, "kind": "L", "price": bars[lo_i]["low"], "tentative": True, "c": None})
    elif dirn == "up":
        out.append({"i": hi_i, "kind": "H", "price": bars[hi_i]["high"], "tentative": True, "c": None})
    return out


def _line(p1, p2):
    (x1, y1), (x2, y2) = p1, p2
    sl = (y2 - y1) / (x2 - x1) if x2 != x1 else 0.0
    return lambda i: y1 + sl * (i - x1)


def _lifecycle(bars, atr14, after_i, bullish, neck, height, invalid_at=None):
    """Walk the bars after the pattern's last swing: Forming -> Confirmed -> Target reached / Failed."""
    n = len(bars)
    state, conf_i, target, done_i = "Forming", None, None, None
    for i in range(after_i + 1, n):
        a = atr14[i] or 0
        c = bars[i]["close"]
        if state == "Forming":
            if invalid_at is not None and ((bullish and c < invalid_at - BREAK_BUF * a) or (not bullish and c > invalid_at + BREAK_BUF * a)):
                return "Invalid", None, None, i            # ran past the head / tops before confirming
            if (bullish and c > neck(i) + CONF_BUF * a) or (not bullish and c < neck(i) - CONF_BUF * a):
                state, conf_i = "Confirmed", i
                target = neck(i) + height if bullish else neck(i) - height
        elif state == "Confirmed":
            if (bullish and bars[i]["high"] >= target) or (not bullish and bars[i]["low"] <= target):
                state, done_i = "Target reached", i
                break
            if (bullish and c <= neck(i) - BREAK_BUF * a) or (not bullish and c >= neck(i) + BREAK_BUF * a):
                state, done_i = "Failed", i
                break
    return state, conf_i, target, done_i


def _pattern(bars, atr14, name, direction, points, neck_pts, height, after_i, invalid_at, last_rank):
    neck = _line(*neck_pts)
    state, conf_i, target, done_i = _lifecycle(bars, atr14, after_i, direction == "bullish", neck, height, invalid_at)
    n = len(bars)
    if state == "Invalid":
        return None
    if state == "Forming" and last_rank > 2:
        return None                                   # a forming pattern must end at one of the last 2 swings
    if state == "Confirmed" and n - 1 - conf_i > CONF_SHOW:
        return None                                   # confirmed long ago without reaching target or failing
    if done_i is not None and n - 1 - done_i > SHOW_DONE:
        return None                                   # finished long ago: no longer shown
    if state == "Forming" and target is None:
        target = neck(n - 1) + height if direction == "bullish" else neck(n - 1) - height
    if target is not None and target <= 0:
        return None                                   # a bearish target below zero: not a meaningful pattern
    r = lambda v: round(v, 2)
    return {
        "name": name, "direction": direction, "state": state,
        "points": [{"date": bars[j]["date"], "price": r(p)} for j, p in points],
        "neckline": [{"date": bars[neck_pts[0][0]]["date"], "price": r(neck_pts[0][1])},
                     {"date": bars[n - 1]["date"], "price": r(neck(n - 1))}],
        "key_level": r(neck(n - 1)),                  # the neckline today: the level that confirms it
        "target": r(target) if target is not None else None,
        "confirmed_on": bars[conf_i]["date"] if conf_i is not None else None,
        "finished_on": bars[done_i]["date"] if done_i is not None else None,
    }


def find_patterns(bars, atr14, zz):
    """Head And Shoulders / Inverse first, then Double Top / Bottom, built the classical way:
      * the right shoulder / second top is the latest confirmed swing of its kind (one of the last
        2 swings, so the pattern is current); the left shoulder / first top is the earlier swing of
        the same kind closest to it in price; the head is the most extreme swing between them;
      * the neckline runs through the highest high (inverse: lowest low) between shoulder and head
        on each side - small wiggles in between are ignored;
      * double tops / bottoms: the two tops within max(1 x ATR, 2%), nothing higher between them,
        neckline at the lowest low between them.
    Checked 2026-12-19 against the reference readings: MU inverse H&S (neckline 743.13), AMD inverse
    H&S (427.69), LLY double top (1,341.46), GOOG double top (260.69)."""
    out = []
    n = len(bars)
    tol = lambda j: max(1.5 * (atr14[j] or 0), 0.03 * bars[j]["close"])    # head & shoulders "level"
    tol2 = lambda j: max(1.0 * (atr14[j] or 0), 0.02 * bars[j]["close"])   # double top / bottom "level"
    sw = [z for z in zz[-PAT_LOOKBACK:] if not z["tentative"]]
    if len(sw) < 3:
        return out
    rank = {id(z): len(zz) - k for k, z in enumerate(zz)}                   # 1 = newest swing
    hi_between = lambda a, b: max(range(a + 1, b), key=lambda i: bars[i]["high"]) if b - a > 1 else None
    lo_between = lambda a, b: min(range(a + 1, b), key=lambda i: bars[i]["low"]) if b - a > 1 else None

    for kind, bear in (("H", True), ("L", False)):
        same = [z for z in sw if z["kind"] == kind]
        if len(same) < 3:
            continue
        rs = same[-1]
        best = None
        for ls_ in same[:-1]:
            mid = [z for z in same if ls_["i"] < z["i"] < rs["i"]]
            if not mid:
                continue
            hd = max(mid, key=lambda z: z["price"]) if bear else min(mid, key=lambda z: z["price"])
            sh_gap = abs(ls_["price"] - rs["price"])
            head_out = (hd["price"] - max(ls_["price"], rs["price"])) if bear else (min(ls_["price"], rs["price"]) - hd["price"])
            t1, t2 = hd["i"] - ls_["i"], rs["i"] - hd["i"]
            if head_out < HS_MIN_HEAD * hd["price"] or sh_gap > 1.5 * tol(rs["i"]) \
                    or not (1 / 3 <= t2 / t1 <= 3):
                continue
            if best is None or sh_gap < best[0]:
                best = (sh_gap, ls_, hd)
        if best:
            _, ls_, hd = best
            pick = lo_between if bear else hi_between
            j1, j2 = pick(ls_["i"], hd["i"]), pick(hd["i"], rs["i"])
            if j1 is not None and j2 is not None:
                key = "low" if bear else "high"
                neck_pts = ((j1, bars[j1][key]), (j2, bars[j2][key]))
                nk = _line(*neck_pts)
                height = (hd["price"] - nk(hd["i"])) if bear else (nk(hd["i"]) - hd["price"])
                if 0 < height <= HS_MAX_HEIGHT * hd["price"] and abs(neck_pts[1][1] - neck_pts[0][1]) <= height:
                    pts = [(ls_["i"], ls_["price"]), neck_pts[0], (hd["i"], hd["price"]), neck_pts[1], (rs["i"], rs["price"])]
                    p = _pattern(bars, atr14, "Head And Shoulders" if bear else "Inverse Head And Shoulders",
                                 "bearish" if bear else "bullish", pts, neck_pts, height, rs["c"], hd["price"], rank[id(rs)])
                    if p:
                        out.append(p)
                        continue                      # a head-and-shoulders on this side: no double on the same swings

        # double top (kind H) / double bottom (kind L)
        c2 = same[-1]
        for c1 in reversed(same[:-1]):
            if not GAP_MIN <= c2["i"] - c1["i"] <= GAP_MAX:
                continue
            inner = [z for z in same if c1["i"] < z["i"] < c2["i"]]
            if bear and any(z["price"] > min(c1["price"], c2["price"]) for z in inner):
                break                                 # a higher top in between: c1 is not the matching top
            if not bear and any(z["price"] < max(c1["price"], c2["price"]) for z in inner):
                break
            if abs(c1["price"] - c2["price"]) > tol2(c2["i"]):
                continue
            j = (lo_between if bear else hi_between)(c1["i"], c2["i"])
            if j is None:
                continue
            neck_v = bars[j]["low"] if bear else bars[j]["high"]
            ref = max(c1["price"], c2["price"]) if bear else min(c1["price"], c2["price"])
            height = (ref - neck_v) if bear else (neck_v - ref)   # from the higher top / lower bottom (reference: LLY target 1,207.67)
            if height < tol(j) or height > DT_MAX_HEIGHT * ref:
                continue
            neck_pts = ((j, neck_v), (c2["i"], neck_v))
            p = _pattern(bars, atr14, "Double Top" if bear else "Double Bottom", "bearish" if bear else "bullish",
                         [(c1["i"], c1["price"]), (j, neck_v), (c2["i"], c2["price"])], neck_pts, height,
                         c2["c"], ref, rank[id(c2)])
            if p:
                out.append(p)
            break
    return out


def fibonacci(bars, atr14, zz):
    """Retracement of the main swing leg (largest of the last 4 legs between major swings)."""
    if len(zz) < 2:
        return None
    legs = [(zz[k], zz[k + 1]) for k in range(max(0, len(zz) - 5), len(zz) - 1)]
    a, b = max(legs, key=lambda ab: abs(ab[1]["price"] - ab[0]["price"]))
    up = b["price"] > a["price"]
    rng = abs(b["price"] - a["price"])
    lv = {f"{k:g}": round(b["price"] - rng * k if up else b["price"] + rng * k, 2) for k in FIB_LEVELS}
    c = bars[-1]["close"]
    tol = BREAK_BUF * (atr14[-1] or 0)
    on = next((k for k, v in lv.items() if k not in ("0", "1") and abs(c - v) <= tol), None)
    return {"from": {"date": bars[a["i"]]["date"], "price": round(a["price"], 2)},
            "to": {"date": bars[b["i"]]["date"], "price": round(b["price"], 2)},
            "direction": "up" if up else "down", "levels": lv, "on_level": on}


# ---------------- TECHNICAL verdict + Tech Score ----------------
W_FAMILY = {"Trend": 0.34, "Momentum": 0.28, "Volume": 0.16, "52-Week": 0.14}
W_SCORE = {"Trend": 35, "Momentum": 25, "Volume": 15, "52-Week": 10, "Relative Strength": 15}
COMMIT = 0.25           # |blend| >= 0.25 -> BUY / SELL
STRONG = 0.55           # |blend| >= 0.55 while trending -> STRONG
ADX_TREND = 25
VERDICT_WORDS = {"STRONG BUY": "Strong Bullish", "BUY": "Bullish", "NEUTRAL": "Neutral",
                 "SELL": "Bearish", "STRONG SELL": "Strong Bearish"}


def _clip(x):
    return max(-1.0, min(1.0, x))


def _sma(xs, n):
    out, s = [], 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


def _ema(xs, n):
    out, e, k = [], None, 2 / (n + 1)
    for x in xs:
        e = x if e is None else e + k * (x - e)
        out.append(e)
    return out


def _rsi(closes, n=14):
    up = dn = None
    out = [None]
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        u, w = max(d, 0), max(-d, 0)
        up = u if up is None else (up * (n - 1) + u) / n
        dn = w if dn is None else (dn * (n - 1) + w) / n
        out.append(100.0 if dn == 0 else 100 - 100 / (1 + up / dn))
    return out


def _adx(bars, n=14):
    """Wilder ADX(14) with +DI / -DI for the last bar."""
    if len(bars) < 2 * n + 1:
        return None, None, None
    tr_s = pdm_s = mdm_s = None
    dxs = []
    adx = None
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        up, dn = h - bars[i - 1]["high"], bars[i - 1]["low"] - l
        pdm = up if up > dn and up > 0 else 0
        mdm = dn if dn > up and dn > 0 else 0
        tr = max(h - l, abs(h - pc), abs(l - pc))
        if tr_s is None:
            tr_s, pdm_s, mdm_s = tr, pdm, mdm
        else:
            tr_s, pdm_s, mdm_s = tr_s - tr_s / n + tr, pdm_s - pdm_s / n + pdm, mdm_s - mdm_s / n + mdm
        pdi = 100 * pdm_s / tr_s if tr_s else 0
        mdi = 100 * mdm_s / tr_s if tr_s else 0
        dx = 100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0
        dxs.append(dx)
        if len(dxs) == n:
            adx = sum(dxs) / n
        elif len(dxs) > n:
            adx = (adx * (n - 1) + dx) / n
    return adx, pdi, mdi


def verdict(bars, atr14, sw_trend, in_trend, levels, bench=None):
    """TECHNICAL verdict + Tech Score for one timeframe's bars (the column uses daily)."""
    n = len(bars)
    if n < 60:
        return {"verdict": None, "reason": "not enough data"}
    c = [b["close"] for b in bars]
    a = atr14[-1] or 0
    ma50, ma200 = _sma(c, 50), _sma(c, 200)
    fam = {}
    # Trend: moving-average posture + market structure
    t = []
    if ma50[-1]:
        t.append(1 if c[-1] > ma50[-1] else -1)
        if ma50[-21]:
            t.append(_clip((ma50[-1] - ma50[-21]) / (2 * a)) if a else 0)
    if ma200[-1]:
        t.append(1 if c[-1] > ma200[-1] else -1)
        t.append(1 if ma50[-1] > ma200[-1] else -1)
    if sw_trend:
        t.append(1 if sw_trend == "bullish" else -1)
    if in_trend:
        t.append(0.5 if in_trend == "bullish" else -0.5)
    if t:
        fam["Trend"] = sum(t) / len(t)
    # Momentum: RSI, MACD vs signal, 20-bar change in ATR units
    r = _rsi(c)
    e12, e26 = _ema(c, 12), _ema(c, 26)
    macd = [x - y for x, y in zip(e12, e26)]
    sig = _ema(macd, 9)
    m = [_clip((r[-1] - 50) / 20)]
    if a:
        m.append(_clip((macd[-1] - sig[-1]) / (0.5 * a)))
        m.append(_clip((c[-1] - c[-21]) / (3 * a)))
    fam["Momentum"] = sum(m) / len(m)
    # Volume: OBV 20-bar slope, 20-bar money flow (only when the source has volume)
    vols = [b["volume"] for b in bars]
    if sum(vols[-20:]) > 0:
        obv = [0]
        for i in range(1, n):
            obv.append(obv[-1] + (vols[i] if c[i] > c[i - 1] else -vols[i] if c[i] < c[i - 1] else 0))
        avg_v = sum(vols[-20:]) / 20
        o = _clip((obv[-1] - obv[-21]) / (20 * avg_v * 0.5)) if avg_v else 0
        mf = sum(((b["close"] - b["low"]) - (b["high"] - b["close"])) / (b["high"] - b["low"]) * b["volume"]
                 for b in bars[-20:] if b["high"] > b["low"]) / max(1, sum(vols[-20:]))
        fam["Volume"] = (o + _clip(mf / 0.2)) / 2
    # 52-week position (252 daily bars / 52 weekly bars)
    span = 52 if n and _is_weekly(bars) else 252
    win = bars[-span:]
    hi, lo = max(b["high"] for b in win), min(b["low"] for b in win)
    if hi > lo:
        fam["52-Week"] = 2 * (c[-1] - lo) / (hi - lo) - 1
    wsum = sum(W_FAMILY[k] for k in fam)
    blend = sum(W_FAMILY[k] * v for k, v in fam.items()) / wsum if wsum else 0
    adx, pdi, mdi = _adx(bars)
    trending = adx is not None and adx >= ADX_TREND
    if blend >= COMMIT:
        v = "STRONG BUY" if blend >= STRONG and trending else "BUY"
    elif blend <= -COMMIT:
        v = "STRONG SELL" if blend <= -STRONG and trending else "SELL"
    else:
        v = "NEUTRAL"
    failure = None
    s1 = (levels.get("support") or [None])[0]
    r1 = (levels.get("resistance") or [None])[0]
    if v in ("BUY", "STRONG BUY") and s1:
        failure = {"name": "S1", "level": s1["level"]}
    elif v in ("SELL", "STRONG SELL") and r1:
        failure = {"name": "R1", "level": r1["level"]}
    # (S1 / R1 are found from the close, so a close beyond them moves the level itself: the
    #  failure check uses the previous bar's level, i.e. a fresh break through the old S1 / R1.)
    # Relative strength: 3-month return vs the benchmark
    rs = None
    if bench and len(bench) > 63 and n > 63:
        bmap = {b["date"]: b["close"] for b in bench}
        d0, d1 = bars[-64]["date"], bars[-1]["date"]
        if d0 in bmap and d1 in bmap and bmap[d0] and c[-64]:
            rs = _clip(((c[-1] / c[-64]) - (bmap[d1] / bmap[d0])) / 0.15)
    sc = dict(fam)
    if rs is not None:
        sc["Relative Strength"] = rs
    tot = sum(W_SCORE[k] for k in sc)
    score = round(sum(W_SCORE[k] * (val + 1) / 2 for k, val in sc.items()) / tot * 100) if tot else None
    return {
        "verdict": v, "words": VERDICT_WORDS[v], "blend": round(blend, 3),
        "families": {k: round(val, 3) for k, val in fam.items()},
        "relative_strength": round(rs, 3) if rs is not None else None,
        "regime": "Trending" if trending else "Ranging", "adx": round(adx, 1) if adx is not None else None,
        "rsi": round(r[-1], 1) if r[-1] is not None else None,
        "tech_score": score, "failure_level": failure,
    }


def _is_weekly(bars):
    from datetime import datetime
    if len(bars) < 3:
        return False
    d1 = datetime.strptime(bars[-2]["date"], "%Y-%m-%d")
    d0 = datetime.strptime(bars[-3]["date"], "%Y-%m-%d")
    return (d1 - d0).days >= 5


def _failure_broken(bars, atr14, v, levels_prev):
    """True when the last close went through the previous bar's S1 (bullish) / R1 (bearish)."""
    if not levels_prev or v["verdict"] in (None, "NEUTRAL"):
        return None
    a = atr14[-1] or 0
    c = bars[-1]["close"]
    if v["verdict"] in ("BUY", "STRONG BUY"):
        s1 = (levels_prev.get("support") or [None])[0]
        if s1 and c < s1["level"] - 0.25 * a:
            return {"name": "S1", "level": s1["level"]}
    else:
        r1 = (levels_prev.get("resistance") or [None])[0]
        if r1 and c > r1["level"] + 0.25 * a:
            return {"name": "R1", "level": r1["level"]}
    return None


def analyse(bars, bench=None):
    """Everything for one timeframe's bars."""
    if len(bars) < INTERNAL_LEN + 2:
        return {"error": f"only {len(bars)} bars"}
    a200 = atr(bars, EQ_ATR_LEN)
    a14 = atr(bars, SR_ATR_LEN)
    sw_events, sw_trend, sw_piv = structure(bars, SWING_LEN) if len(bars) > SWING_LEN + 1 else ([], None, [])
    swing_keys = {(p[1], p[2]) for p in sw_piv}
    in_events, in_trend, in_piv = structure(bars, INTERNAL_LEN, exclude_levels=swing_keys)
    levels = support_resistance(bars, [sw_piv, in_piv], a14)
    zz = zigzag(bars, a14)
    v = verdict(bars, a14, sw_trend, in_trend, levels, bench)
    if v.get("verdict") not in (None, "NEUTRAL") and len(bars) > 1:
        prev = support_resistance(bars[:-1], [[p for p in sw_piv if p[0] < len(bars) - 1],
                                              [p for p in in_piv if p[0] < len(bars) - 1]], a14[:-1])
        broken = _failure_broken(bars, a14, v, prev)
        if broken:
            v["verdict_before_failure"] = v["verdict"]
            v["verdict"], v["words"] = "NEUTRAL", VERDICT_WORDS["NEUTRAL"]
            v["failure_broken"] = broken
    return {
        "last_close": bars[-1]["close"],
        "last_date": bars[-1]["date"],
        "atr14": round(a14[-1], 4) if a14[-1] else None,
        "swing_trend": sw_trend,
        "internal_trend": in_trend,
        "swing_structure": sw_events[-KEEP_STRUCTURE:],
        "internal_structure": in_events[-KEEP_STRUCTURE:],
        "strong_weak": strong_weak(bars, sw_piv, sw_trend),
        "equal_highs_lows": equal_highs_lows(bars, a200),
        "levels": levels,
        "channel": channel(bars, sw_piv, in_piv, a14),
        "trendlines": trendlines(bars, in_piv, a14),
        "patterns": find_patterns(bars, a14, zz),
        "fibonacci": fibonacci(bars, a14, zz),
        "verdict": v,
        "major_swings": [{"kind": z["kind"], "price": round(z["price"], 4), "date": bars[z["i"]]["date"],
                          "tentative": z["tentative"]} for z in zz][-12:],
        "swing_pivots": [{"kind": p[2], "level": round(p[3], 4), "date": bars[p[1]]["date"]} for p in sw_piv],
        "internal_pivots": [{"kind": p[2], "level": round(p[3], 4), "date": bars[p[1]]["date"]} for p in in_piv][-60:],
    }
