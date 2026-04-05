"""
Data fetcher — wraps yfinance with clean error handling.
Returns standardized dicts so the rest of the system doesn't
need to know anything about yfinance internals.
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional


def get_ticker_data(symbol: str) -> dict:
    """
    Pull all data needed for PULSE scoring for a single ticker.
    Returns a dict with keys: info, financials, news, price_history.
    Returns None if the ticker fails to load.
    """
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info or {}

        # Bail early if it looks like a bad ticker
        if not info.get("regularMarketPrice") and not info.get("currentPrice"):
            return None

        return {
            "symbol":        symbol,
            "info":          info,
            "income_q":      _safe_df(ticker.quarterly_income_stmt),
            "income_a":      _safe_df(ticker.income_stmt),
            "balance_sheet": _safe_df(ticker.balance_sheet),
            "cashflow":      _safe_df(ticker.cashflow),
            "earnings_hist": _safe_df(ticker.earnings_history),
            "recommendations": _safe_df(ticker.recommendations),
            "price_history": ticker.history(period="1y", interval="1d"),
            "news":          _safe_news(ticker.news),
            "fetched_at":    datetime.now().isoformat(),
        }
    except Exception as e:
        print(f"  [WARN] Failed to fetch {symbol}: {e}")
        return None


def get_price_history(symbols: list, period: str = "3mo") -> dict[str, pd.DataFrame]:
    """Bulk price fetch for sector/RS calculations."""
    result = {}
    for sym in symbols:
        try:
            df = yf.Ticker(sym).history(period=period, interval="1d")
            if not df.empty:
                result[sym] = df
        except Exception:
            pass
    return result


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _safe_df(obj) -> Optional[pd.DataFrame]:
    try:
        if obj is None:
            return None
        df = pd.DataFrame(obj) if not isinstance(obj, pd.DataFrame) else obj
        return df if not df.empty else None
    except Exception:
        return None


def _safe_news(news_list) -> list:
    if not news_list:
        return []
    result = []
    cutoff = datetime.now() - timedelta(days=30)
    for item in news_list[:20]:
        try:
            ts = item.get("providerPublishTime", 0)
            pub = datetime.fromtimestamp(ts) if ts else datetime.now()
            if pub >= cutoff:
                result.append({
                    "title":     item.get("title", ""),
                    "publisher": item.get("publisher", ""),
                    "published": pub.strftime("%Y-%m-%d"),
                    "url":       item.get("link", ""),
                })
        except Exception:
            continue
    return result


def safe_get(info: dict, *keys, default=None):
    """Try multiple key names, return first that exists."""
    for k in keys:
        v = info.get(k)
        if v is not None and v != "None" and not (isinstance(v, float) and np.isnan(v)):
            return v
    return default


def pct_change_safe(new_val, old_val) -> Optional[float]:
    """Return percentage change or None if inputs are invalid."""
    try:
        if old_val and old_val != 0 and not np.isnan(old_val) and not np.isnan(new_val):
            return (new_val - old_val) / abs(old_val)
    except Exception:
        pass
    return None
