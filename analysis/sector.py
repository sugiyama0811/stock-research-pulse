"""
Sector & Market Context Scorer — 20 points total

Breakdown:
  Sector strength vs SPY    0–10 pts  (1-month and 3-month RS)
  Market regime             0–10 pts  (SPY vs 200MA, breadth proxy)
"""

import numpy as np
import yfinance as yf
from data.fetcher import safe_get
from config import SECTOR_ETFS, BENCHMARK, MARKET_REGIME, SCORING


# yfinance sector name → our ETF mapping
YFINANCE_SECTOR_MAP = {
    "Technology":                  "XLK",
    "Healthcare":                  "XLV",
    "Financial Services":          "XLF",
    "Financial":                   "XLF",
    "Energy":                      "XLE",
    "Industrials":                 "XLI",
    "Consumer Cyclical":           "XLY",
    "Consumer Defensive":          "XLP",
    "Basic Materials":             "XLB",
    "Utilities":                   "XLU",
    "Real Estate":                 "XLRE",
    "Communication Services":      "XLC",
    "Consumer Discretionary":      "XLY",
}


def score_sector_and_market(data: dict, market_data: dict = None) -> dict:
    """
    market_data: pre-fetched dict of {symbol: pd.DataFrame} for SPY + sector ETFs
    (pass this in to avoid re-fetching for every ticker)

    Returns {
        'total': float (0–20),
        'breakdown': dict,
        'metrics': dict,
        'flags': list,
        'market_regime': str,
    }
    """
    info     = data.get("info", {})
    symbol   = data.get("symbol", "")
    breakdown = {}
    metrics   = {}
    flags     = []

    # ── 1. MARKET REGIME (0–10) ───────────────────────────────
    regime_score, regime_name, regime_flags = _score_market_regime(market_data)
    breakdown["market_regime"] = regime_score
    metrics["market_regime"]   = regime_name
    flags.extend(regime_flags)

    # ── 2. SECTOR STRENGTH (0–10) ─────────────────────────────
    sector     = safe_get(info, "sector", default="Unknown")
    sector_etf = YFINANCE_SECTOR_MAP.get(sector)
    sect_score, sect_metrics, sect_flags = _score_sector_strength(sector, sector_etf, market_data)
    breakdown["sector_strength"] = sect_score
    metrics["sector"]            = sector
    metrics["sector_etf"]        = sector_etf or "N/A"
    metrics.update(sect_metrics)
    flags.extend(sect_flags)

    total = sum(breakdown.values())

    return {
        "total":         round(total, 2),
        "breakdown":     breakdown,
        "metrics":       metrics,
        "flags":         flags,
        "market_regime": regime_name,
    }


def fetch_market_context() -> dict:
    """
    Fetch SPY + all sector ETFs in one call.
    Call this ONCE before scoring the full watchlist.
    """
    symbols = [BENCHMARK] + list(SECTOR_ETFS.values())
    data    = {}
    for sym in symbols:
        try:
            df = yf.Ticker(sym).history(period="1y", interval="1d")
            if not df.empty:
                data[sym] = df
        except Exception:
            pass
    return data


# ─────────────────────────────────────────────────────────────
# Sub-scorers
# ─────────────────────────────────────────────────────────────

def _score_market_regime(market_data: dict) -> tuple:
    flags = []
    cfg   = MARKET_REGIME

    if market_data is None or BENCHMARK not in market_data:
        return 5.0, "Unknown", ["Could not fetch market data — using neutral regime"]

    spy_df = market_data[BENCHMARK]
    if spy_df.empty or len(spy_df) < 50:
        return 5.0, "Unknown", []

    spy_close = spy_df["Close"]
    current   = float(spy_close.iloc[-1])
    ma200     = float(spy_close.tail(200).mean()) if len(spy_close) >= 200 else float(spy_close.mean())
    ma50      = float(spy_close.tail(50).mean())

    distance_200 = (current - ma200) / ma200
    distance_50  = (current - ma50)  / ma50

    # 1-month and 3-month SPY performance
    perf_1m  = (current / float(spy_close.iloc[-21])  - 1) if len(spy_close) >= 21  else None
    perf_3m  = (current / float(spy_close.iloc[-63])  - 1) if len(spy_close) >= 63  else None

    if distance_200 >= cfg["bull_threshold"] and distance_50 >= 0:
        regime = "Bull Market"
        score  = 10.0
        flags.append("Market in confirmed uptrend — SPY above 50MA and 200MA")
    elif distance_200 >= 0:
        regime = "Recovering"
        score  = 7.0
        flags.append("Market recovering — SPY above 200MA but showing weakness")
    elif distance_200 >= cfg["bear_threshold"]:
        regime = "Correction"
        score  = 4.0
        flags.append("Market in correction — SPY below 200MA, be selective")
    else:
        regime = "Bear Market"
        score  = 1.0
        flags.append("Bear market conditions — SPY far below 200MA, raise cash")

    if perf_1m is not None:
        flags.append(f"SPY 1-month: {perf_1m:+.1%}")
    if perf_3m is not None:
        flags.append(f"SPY 3-month: {perf_3m:+.1%}")

    return score, regime, flags


def _score_sector_strength(sector: str, etf: str, market_data: dict) -> tuple:
    metrics = {}
    flags   = []
    pts     = 5.0  # neutral default

    if not etf or market_data is None:
        return pts, metrics, flags

    spy_data = market_data.get(BENCHMARK)
    etf_data = market_data.get(etf)

    if spy_data is None or etf_data is None:
        return pts, metrics, ["Sector ETF data unavailable"]

    try:
        # Align on common dates
        spy_c = spy_data["Close"]
        etf_c = etf_data["Close"]

        # 1-month and 3-month relative strength
        def rs(series, n):
            if len(series) >= n:
                return float(series.iloc[-1]) / float(series.iloc[-n]) - 1
            return None

        spy_1m  = rs(spy_c, 21)
        spy_3m  = rs(spy_c, 63)
        etf_1m  = rs(etf_c, 21)
        etf_3m  = rs(etf_c, 63)

        if etf_1m is not None and spy_1m is not None:
            rs_1m = etf_1m - spy_1m
            metrics["sector_rs_1m"] = rs_1m
        else:
            rs_1m = None

        if etf_3m is not None and spy_3m is not None:
            rs_3m = etf_3m - spy_3m
            metrics["sector_rs_3m"] = rs_3m
        else:
            rs_3m = None

        # Score based on relative strength
        if rs_1m is not None and rs_3m is not None:
            avg_rs = (rs_1m + rs_3m) / 2
            if avg_rs >= 0.05:
                pts = 10.0
                flags.append(f"{sector} sector is a leader vs SPY (RS: {avg_rs:+.1%} avg)")
            elif avg_rs >= 0.02:
                pts = 8.0
                flags.append(f"{sector} sector slightly outperforming SPY (RS: {avg_rs:+.1%})")
            elif avg_rs >= -0.02:
                pts = 5.0
            elif avg_rs >= -0.05:
                pts = 3.0
                flags.append(f"{sector} sector lagging SPY (RS: {avg_rs:+.1%})")
            else:
                pts = 1.0
                flags.append(f"{sector} sector significantly underperforming SPY (RS: {avg_rs:+.1%})")

        # Note absolute sector performance
        if etf_1m is not None:
            metrics["sector_perf_1m"] = etf_1m

    except Exception as e:
        flags.append(f"Sector RS calc error: {e}")

    return pts, metrics, flags
