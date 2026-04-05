"""
Technical Entry Scorer — 10 points total (light touch, entry timing only)

Breakdown:
  Trend structure   0–5 pts  (price vs 50MA and 200MA)
  Entry quality     0–5 pts  (RS rank, distance from highs, consolidation)

This is NOT the primary scoring layer — it only refines entry timing.
A stock should already score well on fundamentals + catalyst before
this layer adds value.
"""

import numpy as np
from data.fetcher import safe_get
from config import SCORING


def score_technical(data: dict) -> dict:
    """
    Returns {
        'total': float (0–10),
        'breakdown': dict,
        'metrics': dict,
        'flags': list,
        'entry_zone': str,
    }
    """
    info      = data.get("info", {})
    prices    = data.get("price_history")
    breakdown = {}
    metrics   = {}
    flags     = []

    if prices is None or prices.empty:
        return {
            "total":      5.0,
            "breakdown":  {"trend": 2.5, "entry_quality": 2.5},
            "metrics":    {},
            "flags":      ["No price data available"],
            "entry_zone": "Unknown",
        }

    close = prices["Close"]
    n     = len(close)
    current = float(close.iloc[-1])

    # ── 1. TREND STRUCTURE (0–5) ──────────────────────────────
    trend_score, trend_metrics, trend_flags = _score_trend(close, current, n)
    breakdown["trend"] = trend_score
    metrics.update(trend_metrics)
    flags.extend(trend_flags)

    # ── 2. ENTRY QUALITY (0–5) ────────────────────────────────
    entry_score, entry_metrics, entry_flags, entry_zone = _score_entry_quality(
        close, current, n, info
    )
    breakdown["entry_quality"] = entry_score
    metrics.update(entry_metrics)
    flags.extend(entry_flags)

    total = sum(breakdown.values())

    return {
        "total":      round(total, 2),
        "breakdown":  breakdown,
        "metrics":    metrics,
        "flags":      flags,
        "entry_zone": entry_zone,
    }


# ─────────────────────────────────────────────────────────────
# Sub-scorers
# ─────────────────────────────────────────────────────────────

def _score_trend(close, current, n) -> tuple:
    metrics = {}
    flags   = []
    pts     = 0.0

    ma50  = float(close.tail(SCORING["ma_short"]).mean()) if n >= SCORING["ma_short"] else None
    ma200 = float(close.tail(SCORING["ma_long"]).mean())  if n >= SCORING["ma_long"]  else None

    metrics["ma50"]  = ma50
    metrics["ma200"] = ma200
    metrics["price"] = current

    # Above both MAs = healthiest position
    above_50  = current > ma50  if ma50  is not None else None
    above_200 = current > ma200 if ma200 is not None else None

    if above_50 and above_200:
        pts = 5.0
        flags.append("Price above both 50MA and 200MA — confirmed uptrend")
    elif above_200 and not above_50:
        pts = 3.0
        flags.append("Price above 200MA but below 50MA — pullback in uptrend (possible entry)")
    elif above_50 and not above_200:
        pts = 2.0
        flags.append("Price above 50MA but below 200MA — recovering from downtrend")
    else:
        pts = 0.5
        flags.append("Price below both 50MA and 200MA — avoid or wait for recovery")

    # Golden / death cross detection
    if ma50 and ma200:
        if ma50 > ma200:
            diff = (ma50 - ma200) / ma200
            if diff < 0.02:
                flags.append("Golden cross forming — 50MA approaching 200MA from below")
        else:
            diff = (ma200 - ma50) / ma200
            if diff < 0.02:
                flags.append("Death cross risk — 50MA approaching 200MA from above")

    return pts, metrics, flags


def _score_entry_quality(close, current, n, info) -> tuple:
    metrics    = {}
    flags      = []
    entry_zone = "Watch — no clear entry yet"
    pts        = 0.0

    # ── 52-week range position ────────────────────────────────
    high_52w = safe_get(info, "fiftyTwoWeekHigh")
    low_52w  = safe_get(info, "fiftyTwoWeekLow")

    if high_52w and low_52w and high_52w > low_52w:
        range_pct = (current - low_52w) / (high_52w - low_52w)
        metrics["52w_range_position"] = range_pct
        pct_from_high = (high_52w - current) / high_52w

        if range_pct >= 0.85:
            pts += 2.0
            flags.append(f"Near 52-week high ({range_pct:.0%} of range) — CAN SLIM breakout zone")
            entry_zone = f"Near 52-week high — watch for breakout above ${high_52w:.2f}"
        elif range_pct >= 0.65:
            pts += 1.5
            flags.append(f"In upper range ({range_pct:.0%} of 52w) — constructive")
            entry_zone = f"Upper range — pullback entry toward 50MA"
        elif range_pct >= 0.40:
            pts += 1.0
            entry_zone = f"Mid-range — need catalyst to break out"
        else:
            pts += 0.0
            flags.append(f"Near 52-week low ({range_pct:.0%} of range) — not suitable for momentum buy")
            entry_zone = "Near 52-week low — avoid until base forms"

    # ── Consolidation check (low volatility = base building) ──
    if n >= 20:
        recent_20 = close.tail(20)
        atr_20    = float(recent_20.std()) / current
        metrics["20d_volatility"] = atr_20

        if atr_20 < 0.02:
            pts += 2.0
            flags.append("Very tight consolidation — base building (ideal setup)")
            entry_zone = "Tight base — watch for volume breakout"
        elif atr_20 < 0.04:
            pts += 1.5
            flags.append("Constructive consolidation over last 20 days")
        elif atr_20 > 0.08:
            flags.append("High recent volatility — wait for base to form before entering")

    # ── Relative strength vs SPY (3-month) ───────────────────
    # Uses simple price change since we may not have SPY here
    if n >= SCORING["rs_lookback_days"]:
        rs_period = SCORING["rs_lookback_days"]
        stock_rs  = (current / float(close.iloc[-rs_period])) - 1
        metrics["price_3m_change"] = stock_rs

        if stock_rs >= 0.20:
            pts += 1.0
            flags.append(f"Strong price RS: +{stock_rs:.0%} in 3 months")
        elif stock_rs >= 0.10:
            pts += 0.5
        elif stock_rs <= -0.20:
            flags.append(f"Weak price RS: {stock_rs:.0%} in 3 months — laggard, not leader")

    return min(pts, 5.0), metrics, flags, entry_zone
